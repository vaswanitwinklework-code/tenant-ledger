def test_missing_or_unknown_key_is_rejected(api):
    assert api.get("/me").status_code == 401
    assert api.get("/me", headers={"X-API-Key": "wrong"}).status_code == 401


def test_key_carries_its_role(api, firm):
    assert api.get("/me", headers=firm["reader"]).json()["role"] == "reader"
