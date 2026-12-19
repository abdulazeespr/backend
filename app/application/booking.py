"""Patient use cases. The REST routes and the chat agent both go through these.

`patient_id` always comes from the signed-in user, never from request text.
"""

import datetime as dt
from dataclasses import dataclass, replace

from app.application.ports import HospitalRepository
from app.domain.entities import Appointment, AppointmentStatus, Doctor, DoctorSession
from app.domain.errors import Conflict, NotFound
from app.domain.rules import booking_problem, has_ended


@dataclass(frozen=True)
class Availability:
    doctor: Doctor
    sessions: list[DoctorSession]


async def _open_sessions(repo: HospitalRepository, now: dt.datetime) -> list[DoctorSession]:
    """Sessions that can still be booked."""
    doctors = {d.id for d in await repo.list_doctors() if d.is_active}
    schedules = {s.id for s in await repo.list_schedules() if s.is_active}
    return [
        session
        for session in await repo.list_sessions(now.date())
        if not booking_problem(
            session, session.doctor_id in doctors and session.schedule_id in schedules, now
        )
    ]


async def search_doctors(
    repo: HospitalRepository,
    now: dt.datetime,
    specialty: str | None = None,
    name: str | None = None,
    date: dt.date | None = None,
) -> list[Availability]:
    """Doctors who have at least one bookable session matching the filters."""
    sessions = await _open_sessions(repo, now)
    results = []
    for doctor in await repo.list_doctors():
        if specialty and specialty.casefold() not in doctor.specialty.casefold():
            continue
        if name and name.casefold() not in doctor.name.casefold():
            continue
        matching = [
            s for s in sessions if s.doctor_id == doctor.id and (date is None or s.date == date)
        ]
        if matching:
            results.append(Availability(doctor, matching))
    return results


async def doctor_sessions(
    repo: HospitalRepository, doctor_id: int, now: dt.datetime
) -> list[DoctorSession]:
    doctor = await repo.get_doctor(doctor_id)
    if doctor is None or not doctor.is_active:
        raise NotFound("Doctor not found")
    return [s for s in await _open_sessions(repo, now) if s.doctor_id == doctor_id]


async def book(
    repo: HospitalRepository, patient_id: int, session_id: int, now: dt.datetime
) -> Appointment:
    # The lock makes bookings for one session run one at a time until commit.
    session = await repo.lock_session(session_id)
    if session is None:
        raise NotFound("Session not found")
    if await repo.has_booking(session_id, patient_id):
        raise Conflict("You already have a booking in this session")
    doctor = await repo.get_doctor(session.doctor_id)
    accepting = bool(doctor and doctor.is_active) and any(
        s.id == session.schedule_id and s.is_active for s in await repo.list_schedules()
    )
    if problem := booking_problem(session, accepting, now):
        raise Conflict(problem)
    appointment_id = await repo.add_appointment(session_id, patient_id, session.last_token + 1)
    appointment = await repo.lock_appointment(appointment_id)
    await repo.commit()
    return appointment


async def cancel(
    repo: HospitalRepository, patient_id: int, appointment_id: int, now: dt.datetime
) -> Appointment:
    appointment = await repo.lock_appointment(appointment_id)
    # Someone else's booking looks the same as a missing one.
    if appointment is None or appointment.patient_id != patient_id:
        raise NotFound("Appointment not found")
    if appointment.status is not AppointmentStatus.BOOKED:
        raise Conflict(f"This appointment is already {appointment.status}")
    if has_ended(appointment.date, appointment.end_time, now):
        raise Conflict("This session is over")
    await repo.set_appointment_status(appointment_id, AppointmentStatus.CANCELLED)
    await repo.commit()
    return replace(appointment, status=AppointmentStatus.CANCELLED)
