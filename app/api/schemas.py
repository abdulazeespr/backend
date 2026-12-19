import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.domain.entities import AppointmentStatus, Role, SessionStatus


class PatientLogin(BaseModel):
    name: str = Field(min_length=2, max_length=80, pattern=r"\S.*\S")
    phone: str = Field(max_length=20)


class AdminLogin(BaseModel):
    phone: str = Field(max_length=20)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    name: str
    phone: str
    role: Role


Name = Annotated[str, Field(min_length=2, max_length=80, pattern=r"\S.*\S")]
Fee = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Weekday = Annotated[int, Field(ge=0, le=6)]
MaxTokens = Annotated[int, Field(ge=1, le=500)]


class Patch(BaseModel):
    """Fields may be left out; null is ignored."""

    def changes(self) -> dict:
        return {k: v for k, v in self.model_dump(exclude_unset=True).items() if v is not None}


class DoctorIn(BaseModel):
    name: Name
    specialty: Name
    fee: Fee


class DoctorPatch(Patch):
    name: Name | None = None
    specialty: Name | None = None
    fee: Fee | None = None
    is_active: bool | None = None


class ScheduleIn(BaseModel):
    doctor_id: int
    weekday: Weekday
    start_time: dt.time
    end_time: dt.time
    max_tokens: MaxTokens


class SchedulePatch(Patch):
    weekday: Weekday | None = None
    start_time: dt.time | None = None
    end_time: dt.time | None = None
    max_tokens: MaxTokens | None = None
    is_active: bool | None = None


class SessionPatch(BaseModel):
    status: SessionStatus


class AppointmentPatch(BaseModel):
    status: Literal[AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED]


class BookingIn(BaseModel):
    session_id: int


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class ConfirmIn(BaseModel):
    id: str
    approved: bool
