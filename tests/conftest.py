import pytest
from fastapi.testclient import TestClient

from whackamole.api import create_app
from whackamole.repositories import SQLiteRepository


@pytest.fixture
def repository() -> SQLiteRepository:
    value = SQLiteRepository(":memory:")
    value.initialize()
    return value


@pytest.fixture
def client(repository: SQLiteRepository) -> TestClient:
    return TestClient(create_app(repository))

