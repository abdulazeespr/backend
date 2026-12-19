from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.entities import Role, User
from app.domain.errors import PhoneTaken
from app.infrastructure.models import UserModel


def to_user(model: UserModel) -> User:
    return User(
        id=model.id,
        name=model.name,
        phone=model.phone,
        role=Role(model.role),
        password_hash=model.password_hash,
    )


class SqlUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: int) -> User | None:
        model = await self.session.get(UserModel, user_id)
        return to_user(model) if model else None

    async def get_by_phone(self, phone: str) -> User | None:
        model = await self.session.scalar(select(UserModel).where(UserModel.phone == phone))
        return to_user(model) if model else None

    async def add(
        self, name: str, phone: str, role: Role, password_hash: str | None = None
    ) -> User:
        model = UserModel(name=name, phone=phone, role=role.value, password_hash=password_hash)
        self.session.add(model)
        try:
            await self.session.commit()
        except IntegrityError as error:
            await self.session.rollback()
            raise PhoneTaken("This phone number is already registered") from error
        return to_user(model)
