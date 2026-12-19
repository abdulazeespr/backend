"""The agent with a scripted model: no network, but the real graph, tools and database."""

import json

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from app.agent.graph import build_graph
from app.api.chat import get_graph
from app.infrastructure.database import get_session_factory
from app.infrastructure.tracing import PHONE
from app.main import app
from tests.conftest import Session
from tests.test_booking import ASHA, BINU, session_id, sign_in  # noqa: F401


class ScriptedModel(BaseChatModel):
    replies: list = []
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def calls(*requests) -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[
            {"name": name, "args": args, "id": f"call-{n}-{name}"}
            for n, (name, args) in enumerate(requests)
        ],
    )


@pytest.fixture
def model(client):
    scripted = ScriptedModel()
    graph = build_graph(scripted, MemorySaver())
    app.dependency_overrides[get_graph] = lambda: graph
    app.dependency_overrides[get_session_factory] = lambda: Session
    return scripted


def events(response) -> list[dict]:
    assert response.status_code == 200, response.text
    return [json.loads(line[6:]) for line in response.text.split("\n\n") if line]


def say(client, text="hello"):
    return events(client.post("/chat", json={"message": text}))


def press(client, card, approved=True):
    return events(client.post("/chat/confirm", json={"id": card["id"], "approved": approved}))


def of_type(found, kind):
    return [e for e in found if e["type"] == kind]


def bookings(client):
    return client.get("/me/appointments").json()


def ask_to_book(client, model, session_id):
    model.replies.append(calls(("book_appointment", {"session_id": session_id})))
    [confirm] = of_type(say(client, "book it"), "confirm")
    return confirm["card"]


def test_nothing_is_booked_until_confirm(client, model, session_id):
    card = ask_to_book(client, model, session_id)
    assert (card["action"], card["doctor"]) == ("book", "Dr. Meera Nair")
    assert bookings(client) == []
    assert client.post("/chat", json={"message": "also"}).status_code == 409
    assert client.get("/chat/history").json()["confirm"]["id"] == card["id"]

    model.replies.append(AIMessage("Your token is 1."))
    result = press(client, card)
    assert "Token 1" in of_type(result, "notice")[0]["text"]
    assert of_type(result, "text")[0]["text"] == "Your token is 1."
    assert [b["token_number"] for b in bookings(client)] == [1]
    assert client.post("/chat/confirm", json={"id": card["id"], "approved": True}).status_code == 409


def test_pressing_no_changes_nothing(client, model, session_id):
    card = ask_to_book(client, model, session_id)
    model.replies.append(AIMessage("Okay."))
    assert of_type(press(client, card, approved=False), "notice") == []
    assert bookings(client) == []


def test_booking_stands_even_if_the_model_then_fails(client, model, session_id):
    card = ask_to_book(client, model, session_id)
    model.replies.append(RuntimeError("429 RESOURCE_EXHAUSTED"))
    result = press(client, card)
    assert of_type(result, "notice") and "free limit" in of_type(result, "error")[0]["text"]
    assert len(bookings(client)) == 1


def test_two_writes_in_one_reply_run_once_each(client, model, session_id):
    book = ("book_appointment", {"session_id": session_id})
    model.replies.append(calls(book, book))
    [first] = of_type(say(client), "confirm")
    model.replies.append(AIMessage("Done."))
    result = press(client, first["card"])
    assert of_type(result, "confirm") == []  # the second is refused before asking
    assert len(bookings(client)) == 1


def test_one_patient_cannot_cancel_anothers_booking_by_chat(client, model, session_id):
    card = ask_to_book(client, model, session_id)
    model.replies.append(AIMessage("Done."))
    press(client, card)
    [mine] = bookings(client)

    sign_in(client, BINU)
    model.replies += [
        calls(("cancel_appointment", {"appointment_id": mine["id"]}), ("get_my_appointments", {})),
        AIMessage("I could not find it."),
    ]
    assert of_type(say(client), "confirm") == []
    results = [m.content for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert results == ["No such active booking", "No upcoming bookings."]
    sign_in(client, ASHA)
    assert bookings(client)[0]["status"] == "booked"


def test_search_results_reach_the_model(client, model, session_id):
    model.replies += [calls(("search_doctors", {"specialty": "derma"})), AIMessage("Dr. Meera.")]
    say(client, "skin doctor?")
    [result] = [m for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert json.loads(result.content)[0]["sessions"][0]["session_id"] == session_id
    assert [m["role"] for m in client.get("/chat/history").json()["messages"]] == [
        "user",
        "assistant",
    ]
    assert client.post("/chat/new").status_code == 204
    assert client.get("/chat/history").json()["messages"] == []


def test_busy_model_gives_a_clear_message(client, model, session_id):
    model.replies.append(RuntimeError("503 UNAVAILABLE"))
    [error] = of_type(say(client), "error")
    assert "busy" in error["text"]


def test_phone_numbers_are_masked_for_tracing():
    text = "Call 9876543210 or +91 98765-43210. Fee 300, id 12345."
    assert PHONE.sub("[phone]", text) == "Call [phone] or [phone]. Fee 300, id 12345."
