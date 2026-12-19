"""LangSmith tracing with phone numbers masked. Off when no key is set."""

import re

from langchain_core.tracers import LangChainTracer
from langsmith import Client
from langsmith.anonymizer import create_anonymizer

from app.infrastructure.config import settings

PHONE = re.compile(r"(?<!\d)(\+91[\s-]?)?\d{5}[\s-]?\d{5}(?!\d)")


def tracing_callbacks(project: str | None = None) -> list:
    if not settings.langsmith_api_key:
        return []
    client = Client(
        api_key=settings.langsmith_api_key,
        anonymizer=create_anonymizer([{"pattern": PHONE, "replace": "[phone]"}]),
    )
    return [LangChainTracer(client=client, project_name=project or settings.langsmith_project)]
