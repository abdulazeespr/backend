from fastapi.testclient import TestClient

from app.infrastructure.database import database_is_up
from app.main import app

client = TestClient(app)


def check(db_up: bool):
    app.dependency_overrides[database_is_up] = lambda: db_up
    try:
        return client.get("/health")
    finally:
        app.dependency_overrides.clear()


def test_health_ok():
    response = check(True)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


def test_health_reports_database_down():
    assert check(False).status_code == 503


def test_stream_sends_five_events():
    body = client.get("/health/stream").text
    assert body == "".join(f"data: {n}\n\n" for n in range(1, 6))
