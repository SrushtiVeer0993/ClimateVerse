import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    APP_NAME: str = "ClimateVerse"
    DEMO_MODE: bool = True
    DATABASE_URL: str = "sqlite:///./climateverse.db"
    JWT_SECRET: str = "climateverse-demo-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24 * 7
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"
    COPILOT_USE_OLLAMA: bool = False
    DEBATE_USE_OLLAMA: bool = False
    OLLAMA_TIMEOUT_SECONDS: int = 120
    OLLAMA_MAX_ATTEMPTS: int = 2
    OLLAMA_MAX_CONCURRENCY: int = 1
    OLLAMA_NUM_PREDICT: int = 512
    OLLAMA_SYNTHESIS_NUM_PREDICT: int = 768
    OLLAMA_DEBATE_TIMEOUT_SECONDS: int = 240
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    CORS_ORIGINS: list = ["http://localhost:3000", "http://127.0.0.1:3000"]

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
