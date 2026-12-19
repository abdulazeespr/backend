import asyncio

from app.application.auth import create_admin
from app.infrastructure.repositories import SqlUserRepository
from app.infrastructure.security import Argon2Hasher, create_token
from tests.conftest import Session

PATIENT = {"name": "Asha Kumar", "phone": "9876543210"}
ADMIN = {"phone": "9000000001", "password": "correct-password"}


def make_admin():
    async def run():
        async with Session() as session:
            await create_admin(
                SqlUserRepository(session), Argon2Hasher(), "Admin", ADMIN["phone"], ADMIN["password"]
            )

    asyncio.run(run())


def test_new_patient_is_registered_and_signed_in(client):
    response = client.post("/auth/login", json=PATIENT)
    assert response.status_code == 200
    assert response.json()["role"] == "user"
    assert "httponly" in response.headers["set-cookie"].lower()
    assert client.get("/auth/me").json()["name"] == "Asha Kumar"


def test_returning_patient_keeps_the_same_account(client):
    first = client.post("/auth/login", json=PATIENT).json()
    again = client.post("/auth/login", json={"name": " asha  KUMAR ", "phone": "+91 98765-43210"})
    assert again.json()["id"] == first["id"]


def test_wrong_name_is_rejected(client):
    client.post("/auth/login", json=PATIENT)
    client.cookies.clear()
    response = client.post("/auth/login", json={**PATIENT, "name": "Someone Else"})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_bad_phone_is_rejected(client):
    assert client.post("/auth/login", json={**PATIENT, "phone": "12345"}).status_code == 422


def test_admin_signs_in_with_password(client):
    make_admin()
    assert client.post("/auth/admin/login", json=ADMIN).status_code == 200
    assert client.get("/admin/me").status_code == 200


def test_admin_wrong_password_is_rejected(client):
    make_admin()
    response = client.post("/auth/admin/login", json={**ADMIN, "password": "wrong"})
    assert response.status_code == 401


def test_admin_cannot_use_patient_login(client):
    make_admin()
    response = client.post("/auth/login", json={"name": "Admin", "phone": ADMIN["phone"]})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_patient_cannot_use_admin_routes(client):
    client.post("/auth/login", json=PATIENT)
    assert client.get("/admin/me").status_code == 403
    assert client.post("/auth/admin/login", json={**PATIENT, "password": "x"}).status_code == 401


def test_signed_out_and_forged_requests_are_rejected(client):
    assert client.get("/auth/me").status_code == 401
    client.cookies.set("carequeue_session", create_token(1) + "x")
    assert client.get("/admin/me").status_code == 401


def test_logout(client):
    client.post("/auth/login", json=PATIENT)
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
