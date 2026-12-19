from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.entities import Role, User
from app.infrastructure.database import get_db_session
from app.infrastructure.hospital_repository import SqlHospitalRepository
from app.infrastructure.repositories import SqlUserRepository
from app.infrastructure.security import Argon2Hasher, read_token

SESSION_COOKIE = "carequeue_session"


def get_users(session: AsyncSession = Depends(get_db_session)) -> SqlUserRepository:
    return SqlUserRepository(session)


def get_repo(session: AsyncSession = Depends(get_db_session)) -> SqlHospitalRepository:
    return SqlHospitalRepository(session)


def get_hasher() -> Argon2Hasher:
    return Argon2Hasher()


async def current_user(
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    users: SqlUserRepository = Depends(get_users),
) -> User:
    user_id = read_token(token) if token else None
    # The role comes from the database, not from the token.
    user = await users.get(user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "Please sign in")
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role is not Role.ADMIN:
        raise HTTPException(403, "Admin only")
    return user


async def require_patient(user: User = Depends(current_user)) -> User:
    if user.role is not Role.USER:
        raise HTTPException(403, "Patients only")
    return user
