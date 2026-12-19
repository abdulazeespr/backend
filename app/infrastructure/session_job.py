import asyncio
import logging

from app.application.hospital import add_missing_sessions
from app.infrastructure.clock import hospital_now
from app.infrastructure.database import SessionLocal
from app.infrastructure.hospital_repository import SqlHospitalRepository

logger = logging.getLogger(__name__)


async def keep_sessions_filled(every_seconds: int = 3600) -> None:
    """Move the booking window forward as days pass."""
    while True:
        try:
            async with SessionLocal() as session:
                await add_missing_sessions(SqlHospitalRepository(session), hospital_now())
        except Exception:
            logger.exception("Could not create upcoming sessions")
        await asyncio.sleep(every_seconds)
