from app.application.ports import PasswordHasher, UserRepository
from app.domain.entities import Role, User
from app.domain.errors import InvalidCredentials, PhoneTaken
from app.domain.rules import clean_name, normalize_phone, same_name


async def login_patient(users: UserRepository, name: str, phone: str) -> User:
    """Sign in with name and phone, registering the phone if it is new."""
    phone = normalize_phone(phone)
    user = await users.get_by_phone(phone)
    if user is None:
        try:
            return await users.add(clean_name(name), phone, Role.USER)
        except PhoneTaken:
            # Another request registered this phone first.
            user = await users.get_by_phone(phone)
    # Admin accounts must never open without a password.
    if user is None or user.role is not Role.USER or not same_name(user.name, name):
        raise InvalidCredentials("Name and phone number do not match")
    return user


async def login_admin(
    users: UserRepository, hasher: PasswordHasher, phone: str, password: str
) -> User:
    user = await users.get_by_phone(normalize_phone(phone))
    if (
        user is None
        or user.role is not Role.ADMIN
        or user.password_hash is None
        or not hasher.verify(user.password_hash, password)
    ):
        raise InvalidCredentials("Wrong phone number or password")
    return user


async def create_admin(
    users: UserRepository, hasher: PasswordHasher, name: str, phone: str, password: str
) -> User:
    return await users.add(
        clean_name(name), normalize_phone(phone), Role.ADMIN, hasher.hash(password)
    )
