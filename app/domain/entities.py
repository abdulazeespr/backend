import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"


@dataclass(frozen=True)
class User:
    id: int
    name: str
    phone: str
    role: Role
    password_hash: str | None = None


@dataclass(frozen=True)
class Doctor:
    id: int
    name: str
    specialty: str
    fee: Decimal
    is_active: bool


@dataclass(frozen=True)
class Schedule:
    id: int
    doctor_id: int
    weekday: int  # 0 is Monday
    start_time: dt.time
    end_time: dt.time
    max_tokens: int
    is_active: bool


class SessionStatus(StrEnum):
    OPEN = "open"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class DoctorSession:
    id: int
    doctor_id: int
    schedule_id: int
    doctor_name: str
    date: dt.date
    start_time: dt.time
    end_time: dt.time
    max_tokens: int
    last_token: int
    status: SessionStatus


class AppointmentStatus(StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


@dataclass(frozen=True)
class Appointment:
    id: int
    token_number: int
    status: AppointmentStatus
    patient_name: str
    patient_phone: str
    doctor_name: str
    date: dt.date
    start_time: dt.time
    end_time: dt.time
    patient_id: int
