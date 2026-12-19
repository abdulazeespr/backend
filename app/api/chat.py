import asyncio
import json
from collections import defaultdict
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import conversation
from app.api.deps import require_patient
from app.api.schemas import ChatIn, ConfirmIn
from app.domain.entities import User
from app.infrastructure.chat_threads import current_thread, new_thread
from app.infrastructure.clock import hospital_now
from app.infrastructure.database import get_db_session, get_session_factory
from app.infrastructure.tracing import tracing_callbacks

router = APIRouter(prefix="/chat", tags=["chat"])

# One turn at a time per conversation (a single server process).
turn_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def get_graph(request: Request):
    graph = getattr(request.app.state, "graph", None)
    if graph is None:
        raise HTTPException(503, "The chat assistant is not set up. Add GOOGLE_API_KEY.")
    return graph


async def chat_config(
    user: User = Depends(require_patient),
    db: AsyncSession = Depends(get_db_session),
    session_factory=Depends(get_session_factory),
) -> dict:
    thread_id = await current_thread(db, user.id)
    return {
        "configurable": {
            "thread_id": thread_id,
            "user_id": user.id,
            "session_factory": session_factory,
            "now": hospital_now,
        },
        "recursion_limit": 20,
        "callbacks": tracing_callbacks(),
    }


def stream(lock: asyncio.Lock, events: AsyncIterator[dict]) -> StreamingResponse:
    async def body():
        async with lock:
            async for event in events:
                yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def lock_for(config: dict) -> asyncio.Lock:
    lock = turn_locks[config["configurable"]["thread_id"]]
    if lock.locked():
        raise HTTPException(409, "Please wait for the current reply")
    return lock


@router.post("")
async def send(body: ChatIn, config: dict = Depends(chat_config), graph=Depends(get_graph)):
    lock = lock_for(config)
    if await conversation.pending_confirmation(graph, config):
        raise HTTPException(409, "Please press Confirm or No first")
    return stream(lock, conversation.send(graph, config, body.message))


@router.post("/confirm")
async def confirm(body: ConfirmIn, config: dict = Depends(chat_config), graph=Depends(get_graph)):
    lock = lock_for(config)
    waiting = await conversation.pending_confirmation(graph, config)
    # The id stops an old card from approving a newer request.
    if not waiting or waiting["id"] != body.id:
        raise HTTPException(409, "This request is no longer waiting")
    return stream(lock, conversation.answer(graph, config, body.approved))


@router.get("/history")
async def history(config: dict = Depends(chat_config), graph=Depends(get_graph)) -> dict:
    return {
        "messages": await conversation.history(graph, config),
        "confirm": await conversation.pending_confirmation(graph, config),
    }


@router.post("/new", status_code=204)
async def new_chat(
    user: User = Depends(require_patient), db: AsyncSession = Depends(get_db_session)
) -> None:
    await new_thread(db, user.id)
