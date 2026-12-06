"""Application settings, loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---------------------------------------------------------------
    app_name: str = "AI Code Reviewer"
    app_version: str = "1.0.0"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    # JSON list in env: CORS_ORIGINS='["http://localhost:5173"]'
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # --- Claude ------------------------------------------------------------
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    claude_max_tokens: int = 4096
    agent_max_steps: int = 10
    min_finding_confidence: float = 0.5
    max_findings: int = 25

    # --- GitHub ------------------------------------------------------------
    github_token: str = ""
    github_webhook_secret: str = ""

    # --- Storage / RAG -----------------------------------------------------
    data_dir: Path = Path("./data")
    vector_backend: Literal["chroma", "memory"] = "chroma"
    retrieval_top_k: int = 6
    prefetch_chunks: int = 8
    max_diff_chars: int = 120_000
    max_file_bytes: int = 200_000
    max_repo_files: int = 5_000

    @property
    def db_path(self) -> Path:
        return self.data_dir / "reviews.sqlite3"

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"


@lru_cache
def get_settings() -> Settings:
    return Settings()
