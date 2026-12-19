import datetime as dt
from dataclasses import asdict
from decimal import Decimal

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.entities import (
    Appointment,
    AppointmentStatus,
    Doctor,
    DoctorSession,
    Schedule,
    SessionStatus,
)
from app.infrastructure.models import (
    AppointmentModel as A,
    DoctorModel as D,
    DoctorSessionModel as S,
    ScheduleModel as W,
    UserModel as U,
)


def to_doctor(m: D) -> Doctor:
    return Doctor(m.id, m.name, m.specialty, m.fee, m.is_active)


def to_schedule(m: W) -> Schedule:
    return Schedule(
        m.id, m.doctor_id, m.weekday, m.start_time, m.end_time, m.max_tokens, m.is_active
    )


def to_session(m: S, doctor_name: str) -> DoctorSession:
    return DoctorSession(
        m.id, m.doctor_id, m.schedule_id, doctor_name, m.date, m.start_time, m.end_time,
        m.max_tokens, m.last_token, SessionStatus(m.status),
    )


APPOINTMENTS = (
    select(A, U, D, S)
    .join(U, A.patient_id == U.id)
    .join(S, A.session_id == S.id)
    .join(D, S.doctor_id == D.id)
)


def to_appointment(a: A, patient: U, doctor: D, session: S) -> Appointment:
    return Appointment(
        a.id, a.token_number, AppointmentStatus(a.status), patient.name, patient.phone,
        doctor.name, session.date, session.start_time, session.end_time, a.patient_id,
    )


class SqlHospitalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_doctors(self) -> list[Doctor]:
        return [to_doctor(m) for m in await self.session.scalars(select(D).order_by(D.name))]

    async def get_doctor(self, doctor_id: int) -> Doctor | None:
        model = await self.session.get(D, doctor_id)
        return to_doctor(model) if model else None

    async def add_doctor(self, name: str, specialty: str, fee: Decimal) -> Doctor:
        model = D(name=name, specialty=specialty, fee=fee, is_active=True)
        self.session.add(model)
        await self.session.flush()
        return to_doctor(model)

    async def save_doctor(self, doctor: Doctor) -> None:
        values = asdict(doctor)
        await self.session.execute(update(D).where(D.id == values.pop("id")).values(**values))

    async def list_schedules(self) -> list[Schedule]:
        query = select(W).order_by(W.doctor_id, W.weekday, W.start_time)
        return [to_schedule(m) for m in await self.session.scalars(query)]

    async def add_schedule(self, schedule: Schedule) -> Schedule:
        values = asdict(schedule)
        del values["id"]
        model = W(**values)
        self.session.add(model)
        await self.session.flush()
        return to_schedule(model)

    async def save_schedule(self, schedule: Schedule) -> None:
        values = asdict(schedule)
        await self.session.execute(update(W).where(W.id == values.pop("id")).values(**values))

    async def add_session_if_missing(self, schedule: Schedule, date: dt.date) -> None:
        await self.session.execute(
            insert(S)
            .values(
                doctor_id=schedule.doctor_id,
                schedule_id=schedule.id,
                date=date,
                start_time=schedule.start_time,
                end_time=schedule.end_time,
                max_tokens=schedule.max_tokens,
            )
            .on_conflict_do_nothing(index_elements=["schedule_id", "date"])
        )

    async def delete_unbooked_sessions(self, schedule_ids: list[int], from_date: dt.date) -> None:
        await self.session.execute(
            delete(S).where(
                S.schedule_id.in_(schedule_ids),
                S.date >= from_date,
                S.last_token == 0,
                S.status == SessionStatus.OPEN.value,
            )
        )

    async def list_sessions(self, from_date: dt.date) -> list[DoctorSession]:
        query = (
            select(S, D.name)
            .join(D)
            .where(S.date >= from_date)
            .order_by(S.date, S.start_time, D.name)
        )
        return [to_session(s, name) for s, name in await self.session.execute(query)]

    async def lock_session(self, session_id: int) -> DoctorSession | None:
        query = select(S, D.name).join(D).where(S.id == session_id).with_for_update(of=S)
        query = query.execution_options(populate_existing=True)
        row = (await self.session.execute(query)).first()
        return to_session(*row) if row else None

    async def set_session_status(self, session_id: int, status: SessionStatus) -> None:
        await self.session.execute(
            update(S).where(S.id == session_id).values(status=status.value)
        )

    async def cancel_session_appointments(self, session_id: int) -> None:
        await self.session.execute(
            update(A)
            .where(A.session_id == session_id, A.status == AppointmentStatus.BOOKED.value)
            .values(status=AppointmentStatus.CANCELLED.value)
        )

    async def list_appointments(
        self, date: dt.date | None, doctor_id: int | None
    ) -> list[Appointment]:
        query = APPOINTMENTS.order_by(S.date, D.name, A.token_number)
        if date is not None:
            query = query.where(S.date == date)
        if doctor_id is not None:
            query = query.where(D.id == doctor_id)
        return [to_appointment(*row) for row in await self.session.execute(query)]

    async def lock_appointment(self, appointment_id: int) -> Appointment | None:
        query = APPOINTMENTS.where(A.id == appointment_id).with_for_update(of=A)
        row = (await self.session.execute(query)).first()
        return to_appointment(*row) if row else None

    async def set_appointment_status(
        self, appointment_id: int, status: AppointmentStatus
    ) -> None:
        await self.session.execute(
            update(A).where(A.id == appointment_id).values(status=status.value)
        )

    async def commit(self) -> None:
        await self.session.commit()

    async def has_booking(self, session_id: int, patient_id: int) -> bool:
        query = select(A.id).where(
            A.session_id == session_id,
            A.patient_id == patient_id,
            A.status == AppointmentStatus.BOOKED.value,
        )
        return await self.session.scalar(query) is not None

    async def add_appointment(self, session_id: int, patient_id: int, token_number: int) -> int:
        await self.session.execute(
            update(S).where(S.id == session_id).values(last_token=token_number)
        )
        model = A(session_id=session_id, patient_id=patient_id, token_number=token_number)
        self.session.add(model)
        await self.session.flush()
        return model.id

    async def list_patient_appointments(self, patient_id: int) -> list[Appointment]:
        query = APPOINTMENTS.where(A.patient_id == patient_id).order_by(S.date, S.start_time)
        return [to_appointment(*row) for row in await self.session.execute(query)]
