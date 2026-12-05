import pytest

from conftest import tx


@pytest.fixture
def ledger(api, firm):
    """Q1 activity for one client, plus a deposit in April."""
    rows = [
        ("d1", "deposit", "1000.00", "USD", "2025-01-10"),
        ("w1", "withdrawal", "200.00", "USD", "2025-02-05"),
        ("f1", "fee", "10.00", "USD", "2025-03-31"),
        ("e1", "deposit", "50.00", "EUR", "2025-03-01"),
        ("d2", "deposit", "500.00", "USD", "2025-04-01"),
    ]
    ids = {}
    for external_id, kind, amount, currency, date in rows:
        body = tx(external_id=external_id, type=kind, amount=amount,
                  currency=currency, effective_date=date)
        ids[external_id] = api.post("/transactions", json=body, headers=firm["writer"]).json()["id"]
    return ids


def get(api, firm, path, role="reader"):
    return api.get(path, headers=firm[role])


def test_balance_at_quarter_end_keeps_currencies_apart(api, firm, ledger):
    result = get(api, firm, "/clients/C-001/balance?as_of=2025-03-31").json()
    assert result["balances"] == {"EUR": "50.00", "USD": "790.00"}


def test_correction_changes_today_view_but_old_report_is_reproducible(api, firm, ledger):
    history = get(api, firm, "/clients/C-001/transactions").json()
    before_correction = history[-1]["recorded_at"]
    api.post(f"/transactions/{ledger['d1']}/reverse",
             json={"reason": "wrong client"}, headers=firm["writer"])
    path = "/clients/C-001/balance?as_of=2025-03-31"
    assert get(api, firm, path).json()["balances"]["USD"] == "-210.00"
    old = api.get(path, params={"as_of": "2025-03-31", "known_at": before_correction},
                  headers=firm["reader"]).json()
    assert old["balances"]["USD"] == "790.00"


def test_monthly_summary_nets_out_reversals(api, firm, ledger):
    api.post(f"/transactions/{ledger['w1']}/reverse",
             json={"reason": "never happened"}, headers=firm["writer"])
    months = get(api, firm, "/clients/C-001/summary?year=2025").json()
    february = next(m for m in months if m["month"] == "2025-02")
    assert (february["outflows"], february["net_change"]) == ("0.00", "0.00")
    march = next(m for m in months if m["month"] == "2025-03" and m["currency"] == "USD")
    assert (march["inflows"], march["fees"], march["net_change"]) == ("0.00", "10.00", "-10.00")


@pytest.mark.parametrize("path", [
    "balance", "summary?year=2025", "transactions", "lookup"])
def test_one_firm_cannot_see_another_firms_client(api, new_firm, firm, ledger, path):
    other = new_firm()
    assert get(api, other, f"/clients/C-001/{path}").status_code == 404


def test_same_client_ref_in_two_firms_stays_separate(api, new_firm, firm, ledger):
    other = new_firm()
    api.post("/transactions", json=tx(amount="7.00"), headers=other["writer"])
    assert get(api, other, "/clients/C-001/balance").json()["balances"] == {"USD": "7.00"}


def test_support_sees_no_amounts(api, firm, ledger):
    seen = get(api, firm, "/clients/C-001/lookup", "support").json()
    assert set(seen) == {"client_ref", "entries", "last_recorded_at", "currencies"}
    for path in ("balance", "summary?year=2025", "transactions"):
        assert get(api, firm, f"/clients/C-001/{path}", "support").status_code == 403
    for path in ("/audit", "/possible-duplicates"):
        assert get(api, firm, path, "support").status_code == 403


def test_same_money_under_two_ids_is_flagged_until_reversed(api, new_firm, firm, ledger):
    copy = api.post("/transactions", json=tx(external_id="d1-again", amount="1000.00",
                    effective_date="2025-01-10"), headers=firm["writer"]).json()
    found = get(api, firm, "/possible-duplicates").json()
    assert [d["transaction_ids"] for d in found] == [[ledger["d1"], copy["id"]]]
    assert get(api, new_firm(), "/possible-duplicates").json() == []
    api.post(f"/transactions/{copy['id']}/reverse",
             json={"reason": "duplicate"}, headers=firm["writer"])
    assert get(api, firm, "/possible-duplicates").json() == []
