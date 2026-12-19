import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse

from app.infrastructure.database import database_is_up

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health(response: Response, db_up: bool = Depends(database_is_up)) -> dict[str, str]:
    if not db_up:
        response.status_code = 503
    return {"status": "ok" if db_up else "degraded", "database": "up" if db_up else "down"}


async def ticks() -> AsyncIterator[str]:
    for number in range(1, 6):
        yield f"data: {number}\n\n"
        await asyncio.sleep(0.5)


@router.get("/stream")
async def stream() -> StreamingResponse:
    """Test stream, to check that replies are not buffered on the way to the browser."""
    return StreamingResponse(
        ticks(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
