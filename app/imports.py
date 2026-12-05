"""Bulk CSV import. Each row succeeds or fails on its own, and re-sending a file is safe."""
import csv
import io

from pydantic import ValidationError

from app import db, ledger
from app.auth import Caller
from app.models import TransactionIn

MAX_ROWS = 1000
MAX_BYTES = 1_000_000
COLUMNS = set(TransactionIn.model_fields)


class BadFile(Exception):
    """The file as a whole cannot be read, so nothing is saved."""


def parse(data: bytes) -> list[tuple[int, dict]]:
    if len(data) > MAX_BYTES:
        raise BadFile("file is larger than 1 MB")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = reader.fieldnames or []
        if sorted(header) != sorted(COLUMNS):
            raise BadFile(f"header must be exactly these columns: {', '.join(sorted(COLUMNS))}")
        rows = [(reader.line_num, row) for row in reader]
    except (UnicodeDecodeError, csv.Error):
        raise BadFile("file is not valid UTF-8 CSV")
    if len(rows) > MAX_ROWS:
        raise BadFile(f"at most {MAX_ROWS} rows per file")
    return rows


def import_row(conn, caller: Caller, row: dict) -> dict:
    if None in row:
        return {"status": "rejected", "errors": ["too many values"]}
    try:
        tx = TransactionIn(**row)
    except ValidationError as error:
        return {"status": "rejected", "errors": [
            f"{'.'.join(map(str, e['loc'])) or 'row'}: {e['msg']}" for e in error.errors()
        ]}
    try:
        with conn.transaction():  # one transaction per row
            saved, created = ledger.record(conn, caller, tx)
    except ledger.Conflict as error:
        return {"status": "rejected", "errors": [str(error)]}
    return {"status": "created" if created else "duplicate", "id": saved["id"]}


def run(caller: Caller, data: bytes) -> dict:
    rows = parse(data)
    with db.connect() as conn:
        results = [{"line": line} | import_row(conn, caller, row) for line, row in rows]
        counts = {status: sum(r["status"] == status for r in results)
                  for status in ("created", "duplicate", "rejected")}
        with conn.transaction():
            ledger.audit(conn, caller, "import.completed", **counts)
    return counts | {"rows": results}
