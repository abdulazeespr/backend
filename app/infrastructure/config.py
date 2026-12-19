from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://carequeue:carequeue@localhost:5432/carequeue"
    jwt_secret: str = Field(min_length=32)
    session_hours: int = 12
    cookie_secure: bool = False  # set true when served over HTTPS
    hospital_timezone: str = "Asia/Kolkata"
    session_job_enabled: bool = True
    google_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"
    langsmith_api_key: str = ""
    langsmith_project: str = "carequeue"


settings = Settings()
