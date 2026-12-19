"""Admin use cases: doctors, schedules, sessions and appointments."""

import datetime as dt
from dataclasses import replace
from decimal import Decimal

from app.application.ports import HospitalRepository
from app.domain.entities import Appointment, AppointmentStatus, Doctor, Schedule, SessionStatus
from app.domain.errors import Conflict, NotFound
from app.domain.rules import check_schedule, clean_name, upcoming_dates


async def _add_missing(repo: HospitalRepository, now: dt.datetime) -> None:
    active_doctors = {doctor.id for doctor in await repo.list_doctors() if doctor.is_active}
    for schedule in await repo.list_schedules():
        if schedule.is_active and schedule.doctor_id in active_doctors:
            for date in upcoming_dates(schedule.weekday, schedule.end_time, now):
                await repo.add_session_if_missing(schedule, date)


async def _rebuild(repo: HospitalRepository, schedule_ids: list[int], now: dt.datetime) -> None:
    # Sessions with tokens, and cancelled dates, are left exactly as they are.
    await repo.delete_unbooked_sessions(schedule_ids, now.date())
    await _add_missing(repo, now)


async def add_missing_sessions(repo: HospitalRepository, now: dt.datetime) -> None:
    """Create the dated sessions for the booking window. Safe to run repeatedly."""
    await _add_missing(repo, now)
    await repo.commit()


async def add_doctor(repo: HospitalRepository, name: str, specialty: str, fee: Decimal) -> Doctor:
    doctor = await repo.add_doctor(clean_name(name), clean_name(specialty), fee)
    await repo.commit()
    return doctor


async def update_doctor(
    repo: HospitalRepository, doctor_id: int, changes: dict, now: dt.datetime
) -> Doctor:
    doctor = await repo.get_doctor(doctor_id)
    if doctor is None:
        raise NotFound("Doctor not found")
    updated = replace(doctor, **changes)
    await repo.save_doctor(updated)
    if updated.is_active != doctor.is_active:
        ids = [s.id for s in await repo.list_schedules() if s.doctor_id == doctor_id]
        await _rebuild(repo, ids, now)
    await repo.commit()
    return updated


async def add_schedule(repo: HospitalRepository, new: Schedule, now: dt.datetime) -> Schedule:
    if await repo.get_doctor(new.doctor_id) is None:
        raise NotFound("Doctor not found")
    check_schedule(new, await repo.list_schedules())
    schedule = await repo.add_schedule(new)
    await _add_missing(repo, now)
    await repo.commit()
    return schedule


async def update_schedule(
    repo: HospitalRepository, schedule_id: int, changes: dict, now: dt.datetime
) -> Schedule:
    schedules = await repo.list_schedules()
    current = next((s for s in schedules if s.id == schedule_id), None)
    if current is None:
        raise NotFound("Schedule not found")
    updated = replace(current, **changes)
    check_schedule(updated, schedules)
    await repo.save_schedule(updated)
    await _rebuild(repo, [schedule_id], now)
    await repo.commit()
    return updated


async def set_session_status(
    repo: HospitalRepository, session_id: int, status: SessionStatus
) -> None:
    """Cancel or reopen one date. Cancelling cancels its bookings; reopening does not
    bring them back."""
    if await repo.lock_session(session_id) is None:
        raise NotFound("Session not found")
    await repo.set_session_status(session_id, status)
    if status is SessionStatus.CANCELLED:
        await repo.cancel_session_appointments(session_id)
    await repo.commit()


async def close_appointment(
    repo: HospitalRepository, appointment_id: int, status: AppointmentStatus
) -> Appointment:
    appointment = await repo.lock_appointment(appointment_id)
    if appointment is None:
        raise NotFound("Appointment not found")
    if appointment.status is not AppointmentStatus.BOOKED:
        raise Conflict(f"This appointment is already {appointment.status}")
    await repo.set_appointment_status(appointment_id, status)
    await repo.commit()
    return replace(appointment, status=status)
