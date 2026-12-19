import asyncio
import os

from sqlalchemy.engine import make_url

# Tests use their own database. This must run before the app is imported.
main_url = make_url(
    os.environ.get(
        "DATABASE_URL", "postgresql+asyncpg://carequeue:carequeue@localhost:5432/carequeue"
    )
)
test_url = main_url.set(database=f"{main_url.database}_test")
os.environ["DATABASE_URL"] = test_url.render_as_string(hide_password=False)
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret")
os.environ["SESSION_JOB_ENABLED"] = "false"
# Tests never call Google or LangSmith.
os.environ["GOOGLE_API_KEY"] = ""
os.environ["LANGSMITH_API_KEY"] = ""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.infrastructure.database import get_db_session
from app.main import app

engine = create_async_engine(test_url, poolclass=NullPool)
Session = async_sessionmaker(engine, expire_on_commit=False)


async def create_test_database() -> None:
    admin = create_async_engine(main_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}"'))
        await connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    await admin.dispose()


async def empty_tables() -> None:
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE users, doctors RESTART IDENTITY CASCADE"))


async def override_session():
    async with Session() as session:
        yield session


@pytest.fixture(scope="session")
def database():
    asyncio.run(create_test_database())
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def client(database):
    asyncio.run(empty_tables())
    app.dependency_overrides[get_db_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
