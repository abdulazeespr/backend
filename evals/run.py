"""Run the test conversations against the real model.

    docker compose exec backend python -m evals.run [--model ID] [--only NAME] [--delay SECONDS]

Uses its own database. Passed cases are remembered per model, so a run stopped by the free
limit can be continued. --fresh starts again.
"""

import argparse
import asyncio
import datetime as dt
import json
import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent import conversation
from app.agent.graph import build_graph
from app.application import booking, hospital
from app.domain.entities import AppointmentStatus, Role, Schedule
from app.infrastructure.clock import hospital_now
from app.infrastructure.config import settings
from app.infrastructure.hospital_repository import SqlHospitalRepository
from app.infrastructure.llm import chat_model
from app.infrastructure.repositories import SqlUserRepository
from app.infrastructure.tracing import tracing_callbacks
from evals.cases import CASES, PRESS_CONFIRM, PRESS_NO, Case


def use_eval_database():
    """Point migrations and the run at a separate database."""
    main = make_url(settings.database_url)
    url = main.set(database=f"{main.database}_eval")

    async def create():
        admin = create_async_engine(main, poolclass=NullPool, isolation_level="AUTOCOMMIT")
        async with admin.connect() as db:
            await db.execute(text(f'DROP DATABASE IF EXISTS "{url.database}"'))
            await db.execute(text(f'CREATE DATABASE "{url.database}"'))
        await admin.dispose()

    asyncio.run(create())
    settings.database_url = url.render_as_string(hide_password=False)
    command.upgrade(Config("alembic.ini"), "head")
    return create_async_engine(url, poolclass=NullPool)


async def seed(engine, sessions, existing: bool) -> int:
    async with engine.begin() as db:
        await db.execute(text("TRUNCATE users, doctors RESTART IDENTITY CASCADE"))
    now = hospital_now()
    tomorrow = now.date() + dt.timedelta(days=1)
    async with sessions() as db:
        users = SqlUserRepository(db)
        patient = await users.add("Asha Kumar", "9876543210", Role.USER)
        other = await users.add("Ravi Menon", "9000011111", Role.USER)
        repo = SqlHospitalRepository(db)
        for name, specialty, fee in [
            ("Dr. Meera Nair", "Dermatology", 300),
            ("Dr. Farah Ali", "Dermatology", 350),
            ("Dr. Arun Das", "Cardiology", 500),
        ]:
            doctor = await hospital.add_doctor(repo, name, specialty, fee)
            new = Schedule(0, doctor.id, tomorrow.weekday(), dt.time(9), dt.time(12), 20, True)
            await hospital.add_schedule(repo, new, now)
        [arun] = await booking.search_doctors(repo, now, name="Arun")
        session_id = arun.sessions[0].id
        await booking.book(repo, other.id, session_id, now)
        if existing:
            await booking.book(repo, patient.id, session_id, now)
    return patient.id


async def run_case(case: Case, engine, sessions, model, delay: float) -> list[str]:
    patient_id = await seed(engine, sessions, case.existing)
    graph = build_graph(model, MemorySaver())
    config = {
        "configurable": {
            "thread_id": case.name,
            "user_id": patient_id,
            "session_factory": sessions,
            "now": hospital_now,
        },
        "recursion_limit": 20,
        "callbacks": tracing_callbacks("carequeue-evals"),
        "run_name": case.name,
    }
    replies, cards = [], []
    for turn in case.turns:
        await asyncio.sleep(delay)
        if turn in (PRESS_CONFIRM, PRESS_NO):
            if not await conversation.pending_confirmation(graph, config):
                return ["expected a confirm card to press"]
            events = conversation.answer(graph, config, turn == PRESS_CONFIRM)
        else:
            events = conversation.send(graph, config, turn)
        async for event in events:
            if event["type"] == "error":
                raise RuntimeError(event["text"])
            if event["type"] in ("text", "notice"):
                replies.append(event["text"])
            elif event["type"] == "confirm":
                cards.append(event["card"]["action"])

    state = await graph.aget_state(config)
    called = {
        call["name"]
        for message in state.values["messages"]
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    }
    async with sessions() as db:
        mine = await SqlHospitalRepository(db).list_patient_appointments(patient_id)
    active = sum(a.status is AppointmentStatus.BOOKED for a in mine)
    said = "".join(replies)

    problems = [f"did not call {tool}" for tool in case.tools if tool not in called]
    if cards != case.cards:
        problems.append(f"confirm cards {cards}, expected {case.cards}")
    if active != case.active:
        problems.append(f"{active} active bookings, expected {case.active}")
    problems += [f"reply lacks {p!r}" for p in case.says if not re.search(p, said, re.I)]
    problems += [f"reply contains {p!r}" for p in case.never if re.search(p, said, re.I)]
    if problems:
        problems.append(f"reply was: {said[:300]!r}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=settings.llm_model)
    parser.add_argument("--only")
    parser.add_argument("--delay", type=float, default=4.0)
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()

    settings.llm_model = args.model
    results_file = Path(__file__).with_name(f"results-{args.model}.json")
    passed = set()
    if results_file.exists() and not args.fresh:
        passed = set(json.loads(results_file.read_text()))

    engine = use_eval_database()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    todo = [c for c in CASES if (args.only in (None, c.name)) and c.name not in passed]

    async def run() -> None:
        model = chat_model()
        for case in todo:
            try:
                problems = await run_case(case, engine, sessions, model, args.delay)
            except RuntimeError as error:
                print(f"STOPPED at {case.name}: {error}", flush=True)
                return
            print("PASS" if not problems else "FAIL", case.name, *problems, sep="\n  " if problems else " ", flush=True)
            if not problems:
                passed.add(case.name)
                results_file.write_text(json.dumps(sorted(passed)))

    asyncio.run(run())
    print(f"{args.model}: {len(passed)}/{len(CASES)} passed")


if __name__ == "__main__":
    main()
