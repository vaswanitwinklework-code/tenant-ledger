import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def connect() -> psycopg.Connection:
    """A new connection. Writes must be wrapped in `with conn.transaction():`."""
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)


def init_schema() -> None:
    sql = (Path(__file__).parent / "schema.sql").read_text()
    with connect() as conn, conn.transaction():
        # Lock so that two app processes starting together do not collide.
        conn.execute("SELECT pg_advisory_xact_lock(1)")
        conn.execute(sql)
