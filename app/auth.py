"""API-key authentication. The firm always comes from the key, never from the request."""
import hashlib
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader

from app import db

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass(frozen=True)
class Caller:
    firm_id: int
    key_id: int
    actor: str
    role: str


def hash_key(key: str) -> str:
    # Keys are long and random, so a fast hash is enough (unlike passwords).
    return hashlib.sha256(key.encode()).hexdigest()


def require(*roles: str):
    """Dependency: 401 for a missing or unknown key, 403 for the wrong role."""

    def dependency(key: str | None = Depends(api_key_header)) -> Caller:
        row = None
        if key:
            with db.connect() as conn:
                row = conn.execute(
                    "SELECT firm_id, id AS key_id, actor, role FROM api_keys WHERE key_hash = %s",
                    (hash_key(key),),
                ).fetchone()
        if row is None:
            raise HTTPException(401, "missing or unknown API key")
        if row["role"] not in roles:
            raise HTTPException(403, "this key is not allowed to do that")
        return Caller(**row)

    return dependency
