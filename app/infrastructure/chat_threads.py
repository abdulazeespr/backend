from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import ChatThreadModel


async def new_thread(session: AsyncSession, user_id: int) -> str:
    thread = ChatThreadModel(user_id=user_id)
    session.add(thread)
    await session.commit()
    return str(thread.id)


async def current_thread(session: AsyncSession, user_id: int) -> str:
    query = (
        select(ChatThreadModel.id)
        .where(ChatThreadModel.user_id == user_id)
        .order_by(ChatThreadModel.id.desc())
        .limit(1)
    )
    thread_id = await session.scalar(query)
    return str(thread_id) if thread_id else await new_thread(session, user_id)
