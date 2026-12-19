import datetime as dt

from fastapi import APIRouter, Depends

from app.api.deps import get_repo, require_patient
from app.api.schemas import BookingIn
from app.application import booking
from app.domain.entities import Appointment, DoctorSession, User
from app.infrastructure.clock import hospital_now
from app.infrastructure.hospital_repository import SqlHospitalRepository

router = APIRouter(tags=["patient"])


@router.get("/doctors", dependencies=[Depends(require_patient)])
async def search_doctors(
    specialty: str | None = None,
    name: str | None = None,
    date: dt.date | None = None,
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> list[booking.Availability]:
    return await booking.search_doctors(repo, now, specialty, name, date)


@router.get("/doctors/{doctor_id}/sessions", dependencies=[Depends(require_patient)])
async def doctor_sessions(
    doctor_id: int,
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> list[DoctorSession]:
    return await booking.doctor_sessions(repo, doctor_id, now)


@router.get("/me/appointments")
async def my_appointments(
    user: User = Depends(require_patient), repo: SqlHospitalRepository = Depends(get_repo)
) -> list[Appointment]:
    return await repo.list_patient_appointments(user.id)


@router.post("/me/appointments", status_code=201)
async def book(
    body: BookingIn,
    user: User = Depends(require_patient),
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> Appointment:
    return await booking.book(repo, user.id, body.session_id, now)


@router.post("/me/appointments/{appointment_id}/cancel")
async def cancel(
    appointment_id: int,
    user: User = Depends(require_patient),
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> Appointment:
    return await booking.cancel(repo, user.id, appointment_id, now)
