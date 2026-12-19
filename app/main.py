import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.agent.graph import build_graph
from app.api import admin, auth, chat, health, patient
from app.domain.errors import (
    Conflict,
    DomainError,
    InvalidCredentials,
    InvalidInput,
    InvalidPhone,
    NotFound,
    PhoneTaken,
)
from app.infrastructure.checkpoints import postgres_checkpointer
from app.infrastructure.config import settings
from app.infrastructure.llm import chat_model
from app.infrastructure.session_job import keep_sessions_filled


@asynccontextmanager
async def chat_graph(app: FastAPI):
    if not settings.google_api_key:
        yield
        return
    async with postgres_checkpointer() as checkpointer:
        app.state.graph = build_graph(chat_model(), checkpointer)
        yield


@asynccontextmanager
async def lifespan(app: FastAPI):
    job = asyncio.create_task(keep_sessions_filled()) if settings.session_job_enabled else None
    async with chat_graph(app):
        yield
    if job:
        job.cancel()


app = FastAPI(title="CareQueue API", lifespan=lifespan)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(patient.router)
app.include_router(chat.router)

STATUS_BY_ERROR = {
    InvalidCredentials: 401,
    NotFound: 404,
    PhoneTaken: 409,
    Conflict: 409,
    InvalidPhone: 422,
    InvalidInput: 422,
}


@app.exception_handler(DomainError)
async def domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, STATUS_BY_ERROR.get(type(error), 400))
