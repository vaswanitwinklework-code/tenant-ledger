from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import tx


@pytest.mark.parametrize("bad", [
    {"amount": "-5.00"}, {"amount": "0"}, {"amount": "1.005"}, {"amount": "NaN"},
    {"amount": "1e5"}, {"amount": 10.5}, {"amount": "9" * 20},
    {"currency": "XXX"}, {"currency": "JPY", "amount": "1.50"},
    {"effective_date": "2999-01-01"}, {"effective_date": 0}, {"effective_date": "0001-01-01"},
    {"client_ref": "Jane Doe"}, {"type": "gift"}, {"client_name": "Jane Doe"},
])
def test_bad_data_is_rejected(api, firm, bad):
    response = api.post("/transactions", json=tx(**bad), headers=firm["writer"])
    assert response.status_code == 422


def test_missing_field_is_rejected(api, firm):
    body = tx()
    del body["amount"]
    assert api.post("/transactions", json=body, headers=firm["writer"]).status_code == 422


def test_money_is_exact_and_signed_by_type(api, firm):
    response = api.post("/transactions", json=tx(type="fee", amount="0.1"), headers=firm["writer"])
    assert response.json()["amount"] == "-0.10"


def test_resending_does_not_create_a_second_entry(api, firm):
    first = api.post("/transactions", json=tx(), headers=firm["writer"])
    again = api.post("/transactions", json=tx(), headers=firm["writer"])
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]


def test_same_external_id_with_different_amount_conflicts(api, firm):
    api.post("/transactions", json=tx(), headers=firm["writer"])
    changed = api.post("/transactions", json=tx(amount="999.00"), headers=firm["writer"])
    assert changed.status_code == 409


def test_two_firms_may_use_the_same_external_id(api, new_firm):
    for firm in (new_firm(), new_firm()):
        assert api.post("/transactions", json=tx(), headers=firm["writer"]).status_code == 201


def test_simultaneous_identical_requests_save_one_entry(api, firm):
    send = lambda _: api.post("/transactions", json=tx(), headers=firm["writer"])
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(send, range(20)))
    assert sorted(r.status_code for r in responses) == [200] * 19 + [201]
    assert len({r.json()["id"] for r in responses}) == 1


@pytest.mark.parametrize("role", ["reader", "support"])
def test_only_writers_can_record(api, firm, role):
    assert api.post("/transactions", json=tx(), headers=firm[role]).status_code == 403


@pytest.mark.parametrize("raw", ["NaN", "1e999", '"\\ud800"'])
def test_unprintable_input_gets_422_not_a_crash(api, firm, raw):
    response = api.post("/transactions", content='{"amount": %s}' % raw,
                        headers=firm["writer"] | {"Content-Type": "application/json"})
    assert response.status_code == 422
    assert all(set(e) == {"loc", "msg"} for e in response.json()["detail"])
