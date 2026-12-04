"""Application settings loaded from environment variables and .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Cross-CRM Sync & Conflict Resolution Engine."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["auto", "gemini", "openai", "ollama", "mock"] = Field(
        default="auto", alias="LLM_PROVIDER"
    )
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")

    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    openai_base_url: str | None = Field(default=None, alias="OPENAI_BASE_URL")

    sqlite_db_path: Path = Field(default=Path("data/sync_state.db"), alias="SQLITE_DB_PATH")
    data_dir: Path = Field(default=Path("data/raw"), alias="DATA_DIR")

    confidence_threshold: float = Field(default=0.85, ge=0.0, le=1.0, alias="CONFIDENCE_THRESHOLD")
    llm_max_concurrency: int = Field(default=5, ge=1, le=50, alias="LLM_MAX_CONCURRENCY")
    outbox_poll_interval_seconds: float = Field(
        default=1.0, ge=0.1, le=60.0, alias="OUTBOX_POLL_INTERVAL_SECONDS"
    )

    def resolve_effective_provider(self, force_mock: bool = False) -> str:
        """Select the active LLM backend without crashing when API keys are absent."""
        if force_mock or self.llm_provider == "mock":
            return "mock"
        if self.llm_provider == "gemini":
            return "gemini" if self.gemini_api_key else "mock"
        if self.llm_provider == "openai":
            return "openai" if self.openai_api_key else "mock"
        if self.llm_provider == "ollama":
            return "ollama"
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()
