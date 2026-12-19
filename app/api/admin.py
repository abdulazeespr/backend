import datetime as dt

from fastapi import APIRouter, Depends

from app.api.auth import to_out
from app.api.deps import get_repo, require_admin
from app.api.schemas import (
    AppointmentPatch,
    DoctorIn,
    DoctorPatch,
    ScheduleIn,
    SchedulePatch,
    SessionPatch,
    UserOut,
)
from app.application import hospital
from app.domain.entities import Appointment, Doctor, DoctorSession, Schedule, User
from app.infrastructure.clock import hospital_now
from app.infrastructure.hospital_repository import SqlHospitalRepository

# Every route added here requires the admin role.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/me")
async def admin_me(user: User = Depends(require_admin)) -> UserOut:
    return to_out(user)


@router.get("/doctors")
async def list_doctors(repo: SqlHospitalRepository = Depends(get_repo)) -> list[Doctor]:
    return await repo.list_doctors()


@router.post("/doctors", status_code=201)
async def add_doctor(body: DoctorIn, repo: SqlHospitalRepository = Depends(get_repo)) -> Doctor:
    return await hospital.add_doctor(repo, body.name, body.specialty, body.fee)


@router.patch("/doctors/{doctor_id}")
async def update_doctor(
    doctor_id: int,
    body: DoctorPatch,
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> Doctor:
    return await hospital.update_doctor(repo, doctor_id, body.changes(), now)


@router.get("/schedules")
async def list_schedules(repo: SqlHospitalRepository = Depends(get_repo)) -> list[Schedule]:
    return await repo.list_schedules()


@router.post("/schedules", status_code=201)
async def add_schedule(
    body: ScheduleIn,
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> Schedule:
    new = Schedule(id=0, is_active=True, **body.model_dump())
    return await hospital.add_schedule(repo, new, now)


@router.patch("/schedules/{schedule_id}")
async def update_schedule(
    schedule_id: int,
    body: SchedulePatch,
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> Schedule:
    return await hospital.update_schedule(repo, schedule_id, body.changes(), now)


@router.get("/sessions")
async def list_sessions(
    repo: SqlHospitalRepository = Depends(get_repo),
    now: dt.datetime = Depends(hospital_now),
) -> list[DoctorSession]:
    return await repo.list_sessions(now.date())


@router.patch("/sessions/{session_id}", status_code=204)
async def update_session(
    session_id: int, body: SessionPatch, repo: SqlHospitalRepository = Depends(get_repo)
) -> None:
    await hospital.set_session_status(repo, session_id, body.status)


@router.get("/appointments")
async def list_appointments(
    date: dt.date | None = None,
    doctor_id: int | None = None,
    repo: SqlHospitalRepository = Depends(get_repo),
) -> list[Appointment]:
    return await repo.list_appointments(date, doctor_id)


@router.patch("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: int,
    body: AppointmentPatch,
    repo: SqlHospitalRepository = Depends(get_repo),
) -> Appointment:
    return await hospital.close_appointment(repo, appointment_id, body.status)
