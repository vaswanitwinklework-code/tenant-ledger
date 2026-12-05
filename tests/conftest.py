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
