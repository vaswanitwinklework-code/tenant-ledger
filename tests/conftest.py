import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import create_firm


@pytest.fixture(scope="session")
def api():
    with TestClient(app) as client:  # runs startup, which creates the tables
        yield client


@pytest.fixture
def new_firm(api):
    """Each call makes a fresh firm, so tests never see each other's data."""

    def make() -> dict[str, dict[str, str]]:
        keys = create_firm(f"firm-{uuid.uuid4()}")
        return {role: {"X-API-Key": key} for role, key in keys.items()}

    return make


@pytest.fixture
def firm(new_firm):
    return new_firm()


def tx(**changes) -> dict:
    """A valid transaction body; override only what a test is about."""
    body = {
        "external_id": "ext-1",
        "client_ref": "C-001",
        "type": "deposit",
        "amount": "100.00",
        "currency": "USD",
        "effective_date": "2025-01-15",
    }
    return body | changes
