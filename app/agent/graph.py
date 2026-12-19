"""model -> tools -> model, until the model answers without a tool call.

The tools node runs one call at a time. A confirmation pauses the node and reruns it on
resume, so this keeps an earlier booking from being repeated.
"""

import json

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, MessagesState, StateGraph

from app.agent.prompt import system_prompt
from app.agent.tools import ALL_TOOLS, READ_TOOLS, WRITE_TOOLS, confirmed_write


def pending_calls(messages: list[AnyMessage]) -> list[dict]:
    """Tool calls of the latest model reply that have no result yet."""
    answered = set()
    for message in reversed(messages):
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
        elif isinstance(message, AIMessage):
            return [call for call in message.tool_calls if call["id"] not in answered]
        else:
            break
    return []


async def run_tool(call: dict, config: RunnableConfig) -> str:
    name, args = call["name"], call["args"]
    if name in WRITE_TOOLS:
        content, notice = await confirmed_write(name, args, config)
        if notice:
            # Shown straight from the database, even if the model's next reply fails.
            get_stream_writer()({"notice": notice})
        return content
    if name not in READ_TOOLS:
        return "Unknown tool"
    try:
        result = await READ_TOOLS[name].ainvoke(args, config)
    except ValueError as error:  # arguments that do not match the tool
        return f"Invalid arguments: {error}"
    return result if isinstance(result, str) else json.dumps(result)


def build_graph(model: BaseChatModel, checkpointer: BaseCheckpointSaver):
    with_tools = model.bind_tools(ALL_TOOLS)

    async def call_model(state: MessagesState, config: RunnableConfig):
        now = config["configurable"]["now"]()
        messages = [SystemMessage(system_prompt(now)), *state["messages"]]
        return {"messages": [await with_tools.ainvoke(messages, config)]}

    async def call_tool(state: MessagesState, config: RunnableConfig):
        call = pending_calls(state["messages"])[0]
        content = await run_tool(call, config)
        return {"messages": [ToolMessage(content, tool_call_id=call["id"], name=call["name"])]}

    def after_model(state: MessagesState) -> str:
        return "tools" if pending_calls(state["messages"]) else END

    def after_tool(state: MessagesState) -> str:
        return "tools" if pending_calls(state["messages"]) else "model"

    graph = StateGraph(MessagesState)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tool)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", END])
    graph.add_conditional_edges("tools", after_tool, ["tools", "model"])
    return graph.compile(checkpointer=checkpointer)
