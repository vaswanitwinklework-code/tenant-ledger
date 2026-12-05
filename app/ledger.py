"""Ledger writes. Each function must run inside a database transaction,
so that a change and its audit record are saved together or not at all."""
from psycopg import Connection
from psycopg.types.json import Jsonb

from app.auth import Caller
from app.models import TransactionIn, from_minor


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def audit(conn: Connection, caller: Caller, action: str, transaction_id=None, **details) -> None:
    conn.execute(
        "INSERT INTO audit_log (firm_id, api_key_id, actor, action, transaction_id, details)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (caller.firm_id, caller.key_id, caller.actor, action, transaction_id, Jsonb(details)),
    )


def public(row: dict) -> dict:
    """What the API returns for a transaction. Amounts are signed effects on the balance."""
    return {
        "id": row["id"],
        "external_id": row["external_id"],
        "client_ref": row["client_ref"],
        "type": row["type"],
        "amount": from_minor(row["amount_minor"], row["currency"]),
        "currency": row["currency"],
        "effective_date": row["effective_date"].isoformat(),
        "recorded_at": row["recorded_at"].isoformat(),
        "reverses_id": row["reverses_id"],
    }


def record(conn: Connection, caller: Caller, tx: TransactionIn) -> tuple[dict, bool]:
    """Save a transaction once. Returns (row, created).

    The unique constraint on (firm_id, external_id) decides, not a prior SELECT,
    so two identical requests arriving together still produce one row.
    """
    row = conn.execute(
        "INSERT INTO transactions (firm_id, client_ref, external_id, type, amount_minor,"
        " currency, effective_date, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (firm_id, external_id) DO NOTHING RETURNING *",
        (caller.firm_id, tx.client_ref, tx.external_id, tx.type, tx.signed_minor,
         tx.currency, tx.effective_date, caller.key_id),
    ).fetchone()
    if row:
        audit(conn, caller, "transaction.created", row["id"])
        return row, True

    existing = conn.execute(
        "SELECT * FROM transactions WHERE firm_id = %s AND external_id = %s",
        (caller.firm_id, tx.external_id),
    ).fetchone()
    sent = (tx.client_ref, tx.type, tx.signed_minor, tx.currency, tx.effective_date)
    stored = tuple(existing[k] for k in
                   ("client_ref", "type", "amount_minor", "currency", "effective_date"))
    if sent != stored:
        # Same id, different money: never guess which one is right.
        raise Conflict("external_id already used for a different transaction")
    return existing, False


def reverse(conn: Connection, caller: Caller, transaction_id: int, reason: str) -> dict:
    """Correct a mistake by adding an opposite entry. The original is never touched.

    The reversal keeps the original effective_date, so balances for that date are
    corrected. recorded_at still shows when the correction was made.
    """
    original = conn.execute(
        "SELECT * FROM transactions WHERE firm_id = %s AND id = %s",
        (caller.firm_id, transaction_id),
    ).fetchone()
    if original is None:
        # Same answer for "does not exist" and "belongs to another firm".
        raise NotFound("transaction not found")
    if original["reverses_id"] is not None:
        raise Conflict("a reversal cannot be reversed; record a new transaction instead")
    row = conn.execute(
        "INSERT INTO transactions (firm_id, client_ref, type, amount_minor, currency,"
        " effective_date, reverses_id, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (reverses_id) DO NOTHING RETURNING *",
        (caller.firm_id, original["client_ref"], original["type"], -original["amount_minor"],
         original["currency"], original["effective_date"], original["id"], caller.key_id),
    ).fetchone()
    if row is None:
        raise Conflict("this transaction has already been reversed")
    audit(conn, caller, "transaction.reversed", row["id"], reverses_id=original["id"], reason=reason)
    return row
