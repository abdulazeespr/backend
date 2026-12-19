"""Create the first admin from ADMIN_NAME, ADMIN_PHONE and ADMIN_PASSWORD."""

import asyncio
import os
import sys

from app.application.auth import create_admin
from app.domain.errors import DomainError
from app.infrastructure.database import SessionLocal
from app.infrastructure.repositories import SqlUserRepository
from app.infrastructure.security import Argon2Hasher


async def main() -> None:
    name = os.environ.get("ADMIN_NAME") or "Admin"
    phone = os.environ.get("ADMIN_PHONE", "")
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not phone or len(password) < 8:
        sys.exit("Set ADMIN_PHONE and ADMIN_PASSWORD (8 characters or more) in .env")
    async with SessionLocal() as session:
        try:
            await create_admin(SqlUserRepository(session), Argon2Hasher(), name, phone, password)
        except DomainError as error:
            sys.exit(str(error))
    print("Admin created")


if __name__ == "__main__":
    asyncio.run(main())
