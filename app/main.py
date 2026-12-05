from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app import db
from app.auth import Caller, require


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Tenant Ledger", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(caller: Caller = Depends(require("writer", "reader", "support"))):
    return {"actor": caller.actor, "role": caller.role}
