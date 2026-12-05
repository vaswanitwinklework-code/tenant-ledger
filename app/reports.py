"""Read-only queries. Every one filters on firm_id first.

Totals are per currency: different currencies are never added together.
"""
import datetime as dt

from psycopg import Connection

from app.ledger import NotFound, public
from app.models import from_minor


def require_client(conn: Connection, firm_id: int, client_ref: str) -> None:
    found = conn.execute(
        "SELECT 1 FROM transactions WHERE firm_id = %s AND client_ref = %s LIMIT 1",
        (firm_id, client_ref),
    ).fetchone()
    if not found:
        raise NotFound("client not found")


def balance(conn, firm_id, client_ref, as_of: dt.date | None, known_at: dt.datetime | None):
    """as_of: money moved on or before this date.
    known_at: only count what had been recorded by then (reproduces an old report)."""
    require_client(conn, firm_id, client_ref)
    rows = conn.execute(
        "SELECT currency, SUM(amount_minor) AS total FROM transactions"
        " WHERE firm_id = %(firm)s AND client_ref = %(client)s"
        " AND (%(as_of)s::date IS NULL OR effective_date <= %(as_of)s)"
        " AND (%(known)s::timestamptz IS NULL OR recorded_at <= %(known)s)"
        " GROUP BY currency ORDER BY currency",
        {"firm": firm_id, "client": client_ref, "as_of": as_of, "known": known_at},
    ).fetchall()
    return {r["currency"]: from_minor(int(r["total"]), r["currency"]) for r in rows}


def monthly_summary(conn, firm_id, client_ref, year: int):
    """A reversal counts against the same column as the entry it cancels."""
    require_client(conn, firm_id, client_ref)
    rows = conn.execute(
        "SELECT to_char(effective_date, 'YYYY-MM') AS month, currency,"
        " COALESCE(SUM(amount_minor) FILTER (WHERE type IN ('deposit','transfer_in')), 0) AS inflows,"
        " COALESCE(-SUM(amount_minor) FILTER (WHERE type IN ('withdrawal','transfer_out')), 0) AS outflows,"
        " COALESCE(-SUM(amount_minor) FILTER (WHERE type = 'fee'), 0) AS fees,"
        " SUM(amount_minor) AS net_change"
        " FROM transactions WHERE firm_id = %s AND client_ref = %s"
        " AND effective_date >= %s AND effective_date <= %s"
        " GROUP BY month, currency ORDER BY month, currency",
        (firm_id, client_ref, dt.date(year, 1, 1), dt.date(year, 12, 31)),
    ).fetchall()
    money = ("inflows", "outflows", "fees", "net_change")
    return [r | {k: from_minor(int(r[k]), r["currency"]) for k in money} for r in rows]


def history(conn, firm_id, client_ref, after_id: int, limit: int):
    require_client(conn, firm_id, client_ref)
    rows = conn.execute(
        "SELECT * FROM transactions WHERE firm_id = %s AND client_ref = %s AND id > %s"
        " ORDER BY id LIMIT %s",
        (firm_id, client_ref, after_id, limit),
    ).fetchall()
    return [public(r) for r in rows]


def possible_duplicates(conn, firm_id):
    """Same client, type, money and date under different external ids.

    They may be genuine, so they are only listed for a person to check.
    Reversed entries are left out.
    """
    rows = conn.execute(
        "SELECT client_ref, type, currency, amount_minor, effective_date,"
        " array_agg(id ORDER BY id) AS transaction_ids"
        " FROM transactions t WHERE firm_id = %s AND reverses_id IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.reverses_id = t.id)"
        " GROUP BY client_ref, type, currency, amount_minor, effective_date"
        " HAVING count(*) > 1 ORDER BY effective_date DESC, client_ref LIMIT 200",
        (firm_id,),
    ).fetchall()
    return [
        {k: v for k, v in r.items() if k != "amount_minor"}
        | {"amount": from_minor(r["amount_minor"], r["currency"])}
        for r in rows
    ]


def support_lookup(conn, firm_id, client_ref):
    """Enough to confirm the account exists and is active. No amounts."""
    row = conn.execute(
        "SELECT count(*) AS entries, max(recorded_at) AS last_recorded_at,"
        " array_agg(DISTINCT currency) AS currencies"
        " FROM transactions WHERE firm_id = %s AND client_ref = %s",
        (firm_id, client_ref),
    ).fetchone()
    if row["entries"] == 0:
        raise NotFound("client not found")
    return {"client_ref": client_ref} | row
