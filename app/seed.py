"""Create a firm and one key per role:  python -m app.seed "Northbridge Advisory" """
import secrets
import sys

from app import db
from app.auth import hash_key

ROLES = ("writer", "reader", "support")


def create_firm(name: str) -> dict[str, str]:
    keys = {}
    with db.connect() as conn, conn.transaction():
        firm_id = conn.execute(
            "INSERT INTO firms (name) VALUES (%s) RETURNING id", (name,)
        ).fetchone()["id"]
        for role in ROLES:
            keys[role] = secrets.token_urlsafe(32)
            conn.execute(
                "INSERT INTO api_keys (firm_id, key_hash, role, actor) VALUES (%s, %s, %s, %s)",
                (firm_id, hash_key(keys[role]), role, f"{role}-key"),
            )
    return keys


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('usage: python -m app.seed "Firm name"')
    db.init_schema()
    for role, key in create_firm(sys.argv[1]).items():
        print(f"{role:8} {key}")
