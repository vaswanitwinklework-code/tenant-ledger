from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import db


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Tenant Ledger", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}
