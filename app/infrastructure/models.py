import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        }
    )


def created_at() -> Mapped[dt.datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class UserModel(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(10), unique=True)
    role: Mapped[str] = mapped_column(String(5))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[dt.datetime] = created_at()


class DoctorModel(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    specialty: Mapped[str] = mapped_column(String(80))
    fee: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))


class ScheduleModel(Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("end_time > start_time", name="time_order"),
        CheckConstraint("max_tokens > 0", name="max_tokens"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    weekday: Mapped[int]  # 0 is Monday
    start_time: Mapped[dt.time]
    end_time: Mapped[dt.time]
    max_tokens: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))


class DoctorSessionModel(Base):
    __tablename__ = "doctor_sessions"
    __table_args__ = (
        UniqueConstraint("schedule_id", "date"),
        CheckConstraint("end_time > start_time", name="time_order"),
        CheckConstraint("max_tokens > 0", name="max_tokens"),
        CheckConstraint("last_token >= 0 AND last_token <= max_tokens", name="last_token"),
        CheckConstraint("status IN ('open', 'cancelled')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), index=True)
    schedule_id: Mapped[int] = mapped_column(ForeignKey("schedules.id"))
    date: Mapped[dt.date]
    start_time: Mapped[dt.time]
    end_time: Mapped[dt.time]
    max_tokens: Mapped[int]
    last_token: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")


class AppointmentModel(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("session_id", "token_number"),
        CheckConstraint("status IN ('booked', 'cancelled', 'completed')", name="status"),
        Index(
            "uq_appointments_one_booking_per_patient",
            "session_id",
            "patient_id",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("doctor_sessions.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_number: Mapped[int]
    status: Mapped[str] = mapped_column(String(10), default="booked", server_default="booked")
    created_at: Mapped[dt.datetime] = created_at()


class ChatThreadModel(Base):
    __tablename__ = "chat_threads"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[dt.datetime] = created_at()
