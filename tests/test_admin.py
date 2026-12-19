import asyncio
import datetime as dt

import pytest

from app.infrastructure.clock import hospital_now
from app.infrastructure.models import AppointmentModel, DoctorSessionModel, UserModel
from tests.conftest import Session
from tests.test_auth import ADMIN, make_admin


@pytest.fixture
def admin(client):
    make_admin()
    assert client.post("/auth/admin/login", json=ADMIN).status_code == 200
    return client


def tomorrow() -> dt.date:
    return hospital_now().date() + dt.timedelta(days=1)


def add_doctor(client) -> int:
    body = {"name": "Dr. Meera Nair", "specialty": "Dermatology", "fee": "300"}
    response = client.post("/admin/doctors", json=body)
    assert response.status_code == 201
    return response.json()["id"]


def add_schedule(client, doctor_id, **changes):
    body = {
        "doctor_id": doctor_id,
        "weekday": tomorrow().weekday(),
        "start_time": "09:00",
        "end_time": "12:00",
        "max_tokens": 20,
        **changes,
    }
    return client.post("/admin/schedules", json=body)


def sessions(client):
    return client.get("/admin/sessions").json()


def book(session_id: int) -> None:
    """Booking arrives in Phase 3, so tests write the row directly."""

    async def run():
        async with Session() as db:
            patient = UserModel(name="Asha", phone="9876543210", role="user")
            db.add(patient)
            await db.flush()
            (await db.get(DoctorSessionModel, session_id)).last_token = 1
            db.add(AppointmentModel(session_id=session_id, patient_id=patient.id, token_number=1))
            await db.commit()

    asyncio.run(run())


def test_new_schedule_creates_next_weeks_session(admin):
    assert add_schedule(admin, add_doctor(admin)).status_code == 201
    [session] = sessions(admin)
    assert session["date"] == tomorrow().isoformat()
    assert session["doctor_name"] == "Dr. Meera Nair"


def test_bad_or_overlapping_schedules_are_rejected(admin):
    doctor_id = add_doctor(admin)
    assert add_schedule(admin, doctor_id, end_time="08:00").status_code == 422
    add_schedule(admin, doctor_id)
    assert add_schedule(admin, doctor_id, start_time="11:00", end_time="13:00").status_code == 409
    assert add_schedule(admin, doctor_id, start_time="12:00", end_time="13:00").status_code == 201
    assert add_schedule(admin, 999).status_code == 404


def test_editing_a_schedule_updates_unbooked_sessions_only(admin):
    schedule = add_schedule(admin, add_doctor(admin)).json()
    admin.patch(f"/admin/schedules/{schedule['id']}", json={"max_tokens": 5})
    [session] = sessions(admin)
    assert session["max_tokens"] == 5

    book(session["id"])
    admin.patch(f"/admin/schedules/{schedule['id']}", json={"max_tokens": 9})
    [after] = sessions(admin)
    assert (after["id"], after["max_tokens"]) == (session["id"], 5)


def test_deactivating_a_doctor_removes_empty_sessions(admin):
    doctor_id = add_doctor(admin)
    add_schedule(admin, doctor_id)
    admin.patch(f"/admin/doctors/{doctor_id}", json={"is_active": False})
    assert sessions(admin) == []
    admin.patch(f"/admin/doctors/{doctor_id}", json={"is_active": True})
    assert len(sessions(admin)) == 1


def test_cancelling_a_date_cancels_bookings_and_stays_cancelled(admin):
    schedule = add_schedule(admin, add_doctor(admin)).json()
    session_id = sessions(admin)[0]["id"]
    book(session_id)
    response = admin.patch(f"/admin/sessions/{session_id}", json={"status": "cancelled"})
    assert response.status_code == 204
    [appointment] = admin.get("/admin/appointments").json()
    assert appointment["status"] == "cancelled"

    admin.patch(f"/admin/schedules/{schedule['id']}", json={"max_tokens": 30})
    [session] = sessions(admin)
    assert session["status"] == "cancelled"


def test_completing_an_appointment_and_filters(admin):
    doctor_id = add_doctor(admin)
    add_schedule(admin, doctor_id)
    book(sessions(admin)[0]["id"])
    query = f"/admin/appointments?date={tomorrow()}&doctor_id={doctor_id}"
    [appointment] = admin.get(query).json()
    url = f"/admin/appointments/{appointment['id']}"
    assert admin.patch(url, json={"status": "completed"}).json()["status"] == "completed"
    assert admin.patch(url, json={"status": "cancelled"}).status_code == 409
    assert admin.get("/admin/appointments?date=2000-01-01").json() == []


@pytest.mark.parametrize("path", ["doctors", "schedules", "sessions", "appointments"])
def test_patients_cannot_reach_admin_data(client, path):
    client.post("/auth/login", json={"name": "Asha Kumar", "phone": "9876543210"})
    assert client.get(f"/admin/{path}").status_code == 403
