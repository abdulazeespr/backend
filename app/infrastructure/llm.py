from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI

from app.infrastructure.config import settings


def chat_model() -> BaseChatModel:
    return ChatGoogleGenerativeAI(
        model=settings.llm_model, api_key=settings.google_api_key, max_retries=2, timeout=60
    )
