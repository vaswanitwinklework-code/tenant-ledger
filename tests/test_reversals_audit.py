from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from app import db
from conftest import tx


def record(api, firm, **changes):
    return api.post("/transactions", json=tx(**changes), headers=firm["writer"]).json()


def reverse(api, headers, transaction_id):
    return api.post(f"/transactions/{transaction_id}/reverse",
                    json={"reason": "entered twice"}, headers=headers)


def test_reversal_adds_an_opposite_entry(api, firm):
    original = record(api, firm, type="withdrawal", amount="40.00")
    reversal = reverse(api, firm["writer"], original["id"]).json()
    assert reversal["amount"] == "40.00"
    assert reversal["reverses_id"] == original["id"]
    assert reversal["effective_date"] == original["effective_date"]


def test_cannot_reverse_twice_or_reverse_a_reversal(api, firm):
    original = record(api, firm)
    reversal = reverse(api, firm["writer"], original["id"]).json()
    assert reverse(api, firm["writer"], original["id"]).status_code == 409
    assert reverse(api, firm["writer"], reversal["id"]).status_code == 409


def test_simultaneous_reversals_apply_once(api, firm):
    original = record(api, firm)
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(
            lambda _: reverse(api, firm["writer"], original["id"]).status_code, range(10)))
    assert sorted(codes) == [201] + [409] * 9


def test_another_firm_cannot_reverse_or_see_it(api, new_firm):
    ours, theirs = new_firm(), new_firm()
    original = record(api, ours)
    assert reverse(api, theirs["writer"], original["id"]).status_code == 404
    assert api.get("/audit", headers=theirs["writer"]).json() == []
    assert api.get("/audit?client_ref=C-001", headers=theirs["writer"]).json() == []


def test_audit_says_who_did_what_and_why(api, firm):
    original = record(api, firm)
    reverse(api, firm["writer"], original["id"])
    trail = api.get("/audit?client_ref=C-001", headers=firm["reader"]).json()
    assert [(e["actor"], e["action"]) for e in trail] == [
        ("writer-key", "transaction.created"), ("writer-key", "transaction.reversed")]
    assert trail[1]["details"] == {"reason": "entered twice", "reverses_id": original["id"]}


@pytest.mark.parametrize("statement", [
    "UPDATE transactions SET amount_minor = 1",
    "DELETE FROM transactions",
    "UPDATE audit_log SET actor = 'someone else'",
    "DELETE FROM audit_log",
])
def test_database_refuses_to_rewrite_history(api, firm, statement):
    record(api, firm)
    with db.connect() as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute(statement)
