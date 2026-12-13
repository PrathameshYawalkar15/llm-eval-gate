import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.auth import get_expected_api_key
from src.db import Base, get_db
from src.main import app


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_auth.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    get_expected_api_key.cache_clear()
    monkeypatch.setenv("API_KEY", "unit-test-secret-key")
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    get_expected_api_key.cache_clear()


def test_health_stays_public_with_auth_enabled(auth_client):
    res = auth_client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_protected_routes_require_valid_api_key(auth_client):
    assert auth_client.get("/runs").status_code == 401
    assert auth_client.get("/runs", headers={"X-API-Key": "wrong"}).status_code == 401
    assert auth_client.get("/runs", headers={"X-API-Key": "unit-test-secret-key"}).status_code == 200