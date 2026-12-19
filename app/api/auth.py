from fastapi import APIRouter, Depends, Response

from app.api.deps import SESSION_COOKIE, current_user, get_hasher, get_users
from app.api.schemas import AdminLogin, PatientLogin, UserOut
from app.application import auth
from app.domain.entities import User
from app.infrastructure.config import settings
from app.infrastructure.repositories import SqlUserRepository
from app.infrastructure.security import Argon2Hasher, create_token

router = APIRouter(prefix="/auth", tags=["auth"])


def start_session(response: Response, user: User) -> UserOut:
    response.set_cookie(
        SESSION_COOKIE,
        create_token(user.id),
        max_age=settings.session_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return to_out(user)


def to_out(user: User) -> UserOut:
    return UserOut(id=user.id, name=user.name, phone=user.phone, role=user.role)


@router.post("/login")
async def login(
    body: PatientLogin, response: Response, users: SqlUserRepository = Depends(get_users)
) -> UserOut:
    return start_session(response, await auth.login_patient(users, body.name, body.phone))


@router.post("/admin/login")
async def admin_login(
    body: AdminLogin,
    response: Response,
    users: SqlUserRepository = Depends(get_users),
    hasher: Argon2Hasher = Depends(get_hasher),
) -> UserOut:
    user = await auth.login_admin(users, hasher, body.phone, body.password)
    return start_session(response, user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me")
async def me(user: User = Depends(current_user)) -> UserOut:
    return to_out(user)
