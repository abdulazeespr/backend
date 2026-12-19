"""Tools the model can call. The patient's id comes from the config, set by the server."""

import datetime as dt

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.types import interrupt

from app.application import booking
from app.domain.entities import Appointment, AppointmentStatus, DoctorSession
from app.domain.errors import DomainError
from app.infrastructure.hospital_repository import SqlHospitalRepository


def context(config: RunnableConfig):
    values = config["configurable"]
    return values["user_id"], values["session_factory"], values["now"]()


def day(date: dt.date) -> str:
    return f"{date:%A %d %B %Y} ({date.isoformat()})"


def readable(date: dt.date) -> str:
    """A date as shown to the patient; `day` is for the model."""
    return f"{date:%A} {date.day} {date:%B %Y}"


def describe_session(s: DoctorSession) -> dict:
    return {
        "session_id": s.id,
        "date": day(s.date),
        "time": f"{s.start_time:%H:%M} to {s.end_time:%H:%M}",
        "tokens_left": s.max_tokens - s.last_token,
    }


def describe_appointment(a: Appointment) -> dict:
    return {
        "appointment_id": a.id,
        "doctor": a.doctor_name,
        "date": day(a.date),
        "time": f"{a.start_time:%H:%M} to {a.end_time:%H:%M}",
        "token_number": a.token_number,
        "status": a.status.value,
    }


@tool
async def search_doctors(
    config: RunnableConfig,
    specialty: str | None = None,
    name: str | None = None,
    date: str | None = None,
) -> list[dict] | str:
    """Find doctors with free tokens in the next 7 days. All filters are optional.

    Args:
        specialty: part of a specialty, for example "derma" or "cardio".
        name: part of a doctor's name.
        date: one day as YYYY-MM-DD.
    """
    _, sessions, now = context(config)
    try:
        wanted = dt.date.fromisoformat(date) if date else None
    except ValueError:
        return "date must be YYYY-MM-DD"
    async with sessions() as db:
        found = await booking.search_doctors(
            SqlHospitalRepository(db), now, specialty, name, wanted
        )
    return [
        {
            "doctor_id": a.doctor.id,
            "name": a.doctor.name,
            "specialty": a.doctor.specialty,
            "fee_rupees": str(a.doctor.fee),
            "sessions": [describe_session(s) for s in a.sessions],
        }
        for a in found
    ] or "No doctor with free tokens matches."


@tool
async def get_doctor_sessions(doctor_id: int, config: RunnableConfig) -> list[dict] | str:
    """The bookable sessions of one doctor in the next 7 days."""
    _, sessions, now = context(config)
    async with sessions() as db:
        try:
            found = await booking.doctor_sessions(SqlHospitalRepository(db), doctor_id, now)
        except DomainError as error:
            return str(error)
    return [describe_session(s) for s in found] or "No free tokens in the next 7 days."


@tool
async def get_my_appointments(config: RunnableConfig) -> list[dict] | str:
    """The patient's own bookings with token numbers and status."""
    user_id, sessions, now = context(config)
    async with sessions() as db:
        found = await SqlHospitalRepository(db).list_patient_appointments(user_id)
    recent = [a for a in found if a.date >= now.date()]
    return [describe_appointment(a) for a in recent] or "No upcoming bookings."


@tool
def book_appointment(session_id: int) -> str:
    """Book a token in a session. The patient is asked to confirm before anything is saved."""
    raise NotImplementedError  # handled by confirmed_write


@tool
def cancel_appointment(appointment_id: int) -> str:
    """Cancel the patient's booking. The patient is asked to confirm first."""
    raise NotImplementedError  # handled by confirmed_write


READ_TOOLS = {t.name: t for t in (search_doctors, get_doctor_sessions, get_my_appointments)}
WRITE_TOOLS = {t.name: t for t in (book_appointment, cancel_appointment)}
ALL_TOOLS = [*READ_TOOLS.values(), *WRITE_TOOLS.values()]


async def preview(name: str, args: dict, config: RunnableConfig) -> dict:
    """What the confirm card shows, read from the database and not from the model."""
    user_id, sessions, now = context(config)
    async with sessions() as db:
        repo = SqlHospitalRepository(db)
        if name == "book_appointment":
            for found in await booking.search_doctors(repo, now):
                for s in found.sessions:
                    if s.id == args.get("session_id"):
                        if await repo.has_booking(s.id, user_id):
                            raise DomainError("You already have a booking in this session")
                        return {
                            "action": "book",
                            "doctor": found.doctor.name,
                            "specialty": found.doctor.specialty,
                            "fee": str(found.doctor.fee),
                            "date": readable(s.date),
                            "time": f"{s.start_time:%H:%M} to {s.end_time:%H:%M}",
                        }
            raise DomainError("That session cannot be booked")
        for a in await repo.list_patient_appointments(user_id):
            if a.id == args.get("appointment_id") and a.status is AppointmentStatus.BOOKED:
                return {
                    "action": "cancel",
                    "doctor": a.doctor_name,
                    "date": readable(a.date),
                    "time": f"{a.start_time:%H:%M} to {a.end_time:%H:%M}",
                    "token_number": a.token_number,
                }
        raise DomainError("No such active booking")


async def confirmed_write(name: str, args: dict, config: RunnableConfig) -> tuple[str, str | None]:
    """Pause for the patient's answer, then write.

    Returns the text for the model and, if something changed, a notice for the patient.
    This function runs again from the top on resume, so nothing may be written before
    `interrupt`.
    """
    try:
        card = await preview(name, args, config)
    except DomainError as error:
        return str(error), None

    if not interrupt(card)["approved"]:
        return "The patient pressed No. Nothing was changed.", None

    user_id, sessions, now = context(config)
    async with sessions() as db:
        repo = SqlHospitalRepository(db)
        try:
            if name == "book_appointment":
                made = await booking.book(repo, user_id, args["session_id"], now)
                notice = (
                    f"Booked. Token {made.token_number} with {made.doctor_name} on {readable(made.date)}."
                )
            else:
                made = await booking.cancel(repo, user_id, args["appointment_id"], now)
                notice = f"Cancelled your booking with {made.doctor_name} on {readable(made.date)}."
        except DomainError as error:
            return str(error), f"Nothing was changed: {error}."
    return notice, notice
