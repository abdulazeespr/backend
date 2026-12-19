"""Chat state is kept in Postgres by LangGraph's checkpointer."""

from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.infrastructure.config import settings


@asynccontextmanager
async def postgres_checkpointer():
    url = settings.database_url.replace("+asyncpg", "")
    options = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    async with AsyncConnectionPool(url, kwargs=options, max_size=5, open=False) as pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        yield saver
