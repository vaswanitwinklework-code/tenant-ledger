from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app import db, imports, ledger
from app.auth import Caller, require
from app.models import TransactionIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Tenant Ledger", lifespan=lifespan)

writer = require("writer")


@app.exception_handler(ledger.Conflict)
def on_conflict(request: Request, error: ledger.Conflict):
    return JSONResponse({"detail": str(error)}, status_code=409)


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
