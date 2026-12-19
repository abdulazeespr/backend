"""One patient turn: stream the reply, report a pending confirmation, read history."""

import logging
from collections.abc import AsyncIterator

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from app.agent.graph import pending_calls

logger = logging.getLogger(__name__)

LIMIT_MESSAGE = "The free limit of the AI service is reached. Please try again in a little while."
BUSY_MESSAGE = "The AI service is busy right now. Please try again in a moment."
ERROR_MESSAGE = "Something went wrong. Please try again, or start a new chat."


def error_message(error: Exception) -> str:
    text = str(error)
    if "RESOURCE_EXHAUSTED" in text or "429" in text:
        return LIMIT_MESSAGE
    if any(mark in text for mark in ("UNAVAILABLE", "503", "DEADLINE_EXCEEDED", "504")):
        return BUSY_MESSAGE
    return ERROR_MESSAGE


async def pending_confirmation(graph, config: RunnableConfig) -> dict | None:
    state = await graph.aget_state(config)
    for task in state.tasks:
        for waiting in task.interrupts:
            return {"id": waiting.id, **waiting.value}
    return None


async def history(graph, config: RunnableConfig) -> list[dict]:
    state = await graph.aget_state(config)
    messages = []
    for message in state.values.get("messages", []):
        if isinstance(message, HumanMessage):
            messages.append({"role": "user", "text": message.text})
        elif isinstance(message, AIMessage) and message.text:
            messages.append({"role": "assistant", "text": message.text})
    return messages


async def send(graph, config: RunnableConfig, text: str) -> AsyncIterator[dict]:
    # A turn that failed halfway can leave tool calls without results.
    state = await graph.aget_state(config)
    for call in pending_calls(state.values.get("messages", [])):
        unfinished = ToolMessage("This did not complete.", tool_call_id=call["id"])
        await graph.aupdate_state(config, {"messages": [unfinished]}, as_node="tools")
    async for event in _run(graph, config, {"messages": [HumanMessage(text)]}):
        yield event


async def answer(graph, config: RunnableConfig, approved: bool) -> AsyncIterator[dict]:
    async for event in _run(graph, config, Command(resume={"approved": approved})):
        yield event


async def _run(graph, config: RunnableConfig, graph_input) -> AsyncIterator[dict]:
    try:
        stream = graph.astream(graph_input, config, stream_mode=["messages", "custom"])
        async for mode, data in stream:
            if mode == "custom":
                yield {"type": "notice", "text": data["notice"]}
            else:
                chunk, meta = data
                if meta.get("langgraph_node") == "model" and chunk.text:
                    yield {"type": "text", "text": chunk.text}
        if waiting := await pending_confirmation(graph, config):
            yield {"type": "confirm", "card": waiting}
    except Exception as error:
        logger.exception("Chat turn failed")
        yield {"type": "error", "text": error_message(error)}
    yield {"type": "done"}
