import datetime as dt
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime

from app import db, imports, ledger, reports
from app.auth import Caller, require
from app.models import CLIENT_REF_PATTERN, ReversalIn, TransactionIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Tenant Ledger", lifespan=lifespan)

writer = require("writer")
reader = require("writer", "reader")  # may see amounts and history
anyone = require("writer", "reader", "support")
ClientRef = Path(pattern=CLIENT_REF_PATTERN)


@app.exception_handler(RequestValidationError)
def on_invalid_input(request: Request, error: RequestValidationError):
    # Say where and why, but never echo the input: it may hold personal data,
    # and values like NaN cannot be written back as JSON (that caused a 500).
    def safe(part) -> str:
        return str(part).encode("utf-8", "replace").decode()

    detail = [{"loc": [safe(p) for p in e["loc"]], "msg": e["msg"]} for e in error.errors()]
    return JSONResponse({"detail": detail}, status_code=422)


@app.exception_handler(ledger.Conflict)
def on_conflict(request: Request, error: ledger.Conflict):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(ledger.NotFound)
def on_not_found(request: Request, error: ledger.NotFound):
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(imports.BadFile)
def on_bad_file(request: Request, error: imports.BadFile):
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(caller: Caller = Depends(anyone)):
    return {"actor": caller.actor, "role": caller.role}


@app.post("/transactions", status_code=201)
def create_transaction(tx: TransactionIn, response: Response, caller: Caller = Depends(writer)):
    with db.connect() as conn, conn.transaction():
        row, created = ledger.record(conn, caller, tx)
    if not created:
        response.status_code = 200  # a safe retry: nothing new was saved
    return ledger.public(row)


@app.post("/imports")
def import_csv(data: bytes = Body(media_type="text/csv"), caller: Caller = Depends(writer)):
    return imports.run(caller, data)


@app.post("/transactions/{transaction_id}/reverse", status_code=201)
def reverse_transaction(
    body: ReversalIn,
    transaction_id: int = Path(ge=1, le=2**63 - 1),
    caller: Caller = Depends(writer),
):
    with db.connect() as conn, conn.transaction():
        row = ledger.reverse(conn, caller, transaction_id, body.reason)
    return ledger.public(row)


@app.get("/audit")
def audit_trail(
    client_ref: str | None = Query(None, pattern=CLIENT_REF_PATTERN),
    after_id: int = Query(0, ge=0, le=2**63 - 1),
    limit: int = Query(100, ge=1, le=500),
    caller: Caller = Depends(reader),
):
    """Who changed what, and when. Oldest first; page with after_id."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT a.id, a.at, a.actor, a.action, a.transaction_id, t.client_ref, a.details"
            " FROM audit_log a LEFT JOIN transactions t ON t.id = a.transaction_id"
            " WHERE a.firm_id = %(firm)s AND a.id > %(after)s"
            " AND (%(client)s::text IS NULL OR t.client_ref = %(client)s)"
            " ORDER BY a.id LIMIT %(limit)s",
            {"firm": caller.firm_id, "after": after_id, "client": client_ref, "limit": limit},
        ).fetchall()


@app.get("/clients/{client_ref}/balance")
def client_balance(
    client_ref: str = ClientRef,
    as_of: dt.date | None = None,
    known_at: AwareDatetime | None = None,  # must include a timezone
    caller: Caller = Depends(reader),
):
    with db.connect() as conn:
        balances = reports.balance(conn, caller.firm_id, client_ref, as_of, known_at)
    return {"client_ref": client_ref, "as_of": as_of, "known_at": known_at, "balances": balances}


@app.get("/clients/{client_ref}/summary")
def client_summary(
    year: int = Query(ge=1900, le=9999),
    client_ref: str = ClientRef,
    caller: Caller = Depends(reader),
):
    with db.connect() as conn:
        return reports.monthly_summary(conn, caller.firm_id, client_ref, year)


@app.get("/clients/{client_ref}/transactions")
def client_history(
    client_ref: str = ClientRef,
    after_id: int = Query(0, ge=0, le=2**63 - 1),
    limit: int = Query(100, ge=1, le=500),
    caller: Caller = Depends(reader),
):
    with db.connect() as conn:
        return reports.history(conn, caller.firm_id, client_ref, after_id, limit)


@app.get("/clients/{client_ref}/lookup")
def client_lookup(client_ref: str = ClientRef, caller: Caller = Depends(anyone)):
    with db.connect() as conn:
        return reports.support_lookup(conn, caller.firm_id, client_ref)


@app.get("/possible-duplicates")
def duplicates(caller: Caller = Depends(reader)):
    with db.connect() as conn:
        return reports.possible_duplicates(conn, caller.firm_id)
