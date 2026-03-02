"""
config.py — Central settings loaded from environment variables.
Pydantic-settings validates types at startup; missing required vars fail fast.
"""
from pydantic_settings import BaseSettings
from pydantic import AnyHttpUrl
from typing import List
import json


class Settings(BaseSettings):
    # ── Groq ────────────────────────────────────────────────────────────────
    GROQ_API_KEY: str
    GROQ_STT_MODEL: str = "whisper-large-v3"
    GROQ_LLM_MODEL: str = "llama-3.1-8b-instant"

    # ── MongoDB ──────────────────────────────────────────────────────────────
    MONGO_URI: str = "mongodb://mongo:27017"
    MONGO_DB_NAME: str = "real_estate"

    # ── App ──────────────────────────────────────────────────────────────────
    APP_ENV: str = "production"
    SECRET_KEY: str = "change_me"
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost",
        "http://localhost:80",
        "http://localhost:3000",
    ]

    # ── Confidence ───────────────────────────────────────────────────────────
    CONFIDENCE_THRESHOLD: float = 0.7

    # ── Session ──────────────────────────────────────────────────────────────
    # Seconds before an awaiting-confirmation session is auto-cancelled.
    # Prevents sessions from leaking if the user walks away.
    CONFIRMATION_TIMEOUT_SECS: int = 120

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
