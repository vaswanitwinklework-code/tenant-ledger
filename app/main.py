from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Path, Query, Request, Response
from fastapi.responses import JSONResponse

from app import db, imports, ledger
from app.auth import Caller, require
from app.models import CLIENT_REF_PATTERN, ReversalIn, TransactionIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Tenant Ledger", lifespan=lifespan)

writer = require("writer")
reader = require("writer", "reader")  # may see amounts and history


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
def me(caller: Caller = Depends(require("writer", "reader", "support"))):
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
