import asyncio
import datetime as dt

import pytest

from app.application import booking
from app.domain.errors import Conflict
from app.infrastructure.clock import hospital_now
from app.infrastructure.hospital_repository import SqlHospitalRepository
from app.infrastructure.models import DoctorSessionModel, UserModel
from app.main import app
from tests.conftest import Session
from tests.test_admin import add_doctor, add_schedule, tomorrow
from tests.test_auth import ADMIN, make_admin

ASHA = {"name": "Asha Kumar", "phone": "9876543210"}
BINU = {"name": "Binu Das", "phone": "9876500000"}


def sign_in(client, patient):
    client.cookies.clear()
    assert client.post("/auth/login", json=patient).status_code == 200


def as_admin(client):
    client.cookies.clear()
    assert client.post("/auth/admin/login", json=ADMIN).status_code == 200


@pytest.fixture
def session_id(client):
    """A doctor with a two-token session tomorrow."""
    make_admin()
    as_admin(client)
    add_schedule(client, add_doctor(client), max_tokens=2)
    result = client.get("/admin/sessions").json()[0]["id"]
    sign_in(client, ASHA)
    return result


def book(client, session_id):
    return client.post("/me/appointments", json={"session_id": session_id})


def test_search_book_and_see_token(client, session_id):
    query = f"/doctors?specialty=derma&name=meera&date={tomorrow()}"
    [found] = client.get(query).json()
    assert found["sessions"][0]["id"] == session_id
    assert client.get("/doctors?specialty=cardio").json() == []

    response = book(client, session_id)
    assert response.status_code == 201
    assert response.json()["token_number"] == 1
    [mine] = client.get("/me/appointments").json()
    assert (mine["token_number"], mine["status"]) == (1, "booked")


def test_one_booking_per_patient_and_token_limit(client, session_id):
    book(client, session_id)
    assert book(client, session_id).status_code == 409
    sign_in(client, BINU)
    assert book(client, session_id).json()["token_number"] == 2
    sign_in(client, {"name": "Cyril", "phone": "9876511111"})
    assert book(client, session_id).json()["detail"] == "No tokens left for this session"
    assert client.get("/doctors").json() == []


def test_cancelled_token_numbers_are_not_reused(client, session_id):
    first = book(client, session_id).json()
    url = f"/me/appointments/{first['id']}/cancel"
    assert client.post(url).json()["status"] == "cancelled"
    assert client.post(url).status_code == 409
    assert book(client, session_id).json()["token_number"] == 2


def test_patients_cannot_see_or_cancel_others_bookings(client, session_id):
    first = book(client, session_id).json()
    sign_in(client, BINU)
    assert client.get("/me/appointments").json() == []
    assert client.post(f"/me/appointments/{first['id']}/cancel").status_code == 404


def test_cancelled_date_and_deactivated_doctor_cannot_be_booked(client, session_id):
    as_admin(client)
    client.patch(f"/admin/sessions/{session_id}", json={"status": "cancelled"})
    sign_in(client, ASHA)
    assert book(client, session_id).json()["detail"] == "This date has been cancelled"

    as_admin(client)
    client.patch(f"/admin/sessions/{session_id}", json={"status": "open"})
    sign_in(client, BINU)
    book(client, session_id)
    as_admin(client)
    [doctor] = client.get("/admin/doctors").json()
    client.patch(f"/admin/doctors/{doctor['id']}", json={"is_active": False})
    sign_in(client, ASHA)
    assert book(client, session_id).status_code == 409


def test_finished_session_cannot_be_booked(client, session_id):
    later = dt.datetime.combine(tomorrow(), dt.time(23))
    app.dependency_overrides[hospital_now] = lambda: later
    assert book(client, session_id).json()["detail"] == "This session is over"


def test_admin_and_signed_out_users_cannot_book(client, session_id):
    as_admin(client)
    assert book(client, session_id).status_code == 403
    client.cookies.clear()
    assert book(client, session_id).status_code == 401


def set_limit_and_add_patients(session_id, limit, count) -> list[int]:
    async def run():
        async with Session() as db:
            (await db.get(DoctorSessionModel, session_id)).max_tokens = limit
            patients = [
                UserModel(name=f"P{n}", phone=f"8{n:09d}", role="user") for n in range(count)
            ]
            db.add_all(patients)
            await db.commit()
            return [p.id for p in patients]

    return asyncio.run(run())


def book_all_at_once(session_id, patient_ids):
    """Each booking runs on its own database connection, at the same time."""

    async def one(patient_id):
        async with Session() as db:
            try:
                repo = SqlHospitalRepository(db)
                made = await booking.book(repo, patient_id, session_id, hospital_now())
                return made.token_number
            except Conflict:
                return None

    async def run():
        return await asyncio.gather(*(one(p) for p in patient_ids))

    return asyncio.run(run())


def test_parallel_bookings_give_each_token_once(session_id):
    patients = set_limit_and_add_patients(session_id, limit=20, count=50)
    results = book_all_at_once(session_id, patients)
    assert sorted(t for t in results if t) == list(range(1, 21))
    assert results.count(None) == 30


def test_parallel_requests_from_one_patient_book_once(session_id):
    [patient] = set_limit_and_add_patients(session_id, limit=20, count=1)
    results = book_all_at_once(session_id, [patient] * 10)
    assert [t for t in results if t] == [1]
