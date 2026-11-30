"""Application settings loaded from environment variables and ``.env`` files."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent

# backend/.env takes precedence over the project-root .env; real env vars beat both.
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(PROJECT_DIR / ".env", override=False)

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass(frozen=True)
class Settings:
    GEMINI_API_KEY: str | None
    GEMINI_MODEL: str
    REPO_CACHE_DIR: Path
    MAX_REPO_SIZE_MB: int
    MAX_ANALYZED_FILES: int

    @property
    def max_repo_bytes(self) -> int:
        return self.MAX_REPO_SIZE_MB * 1024 * 1024

    @property
    def llm_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY)


@lru_cache
def get_settings() -> Settings:
    cache_dir = os.getenv("REPO_CACHE_DIR", "").strip()
    return Settings(
        GEMINI_API_KEY=(os.getenv("GEMINI_API_KEY") or "").strip() or None,
        GEMINI_MODEL=(os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL,
        REPO_CACHE_DIR=Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "repo_explainer_cache",
        MAX_REPO_SIZE_MB=_int_env("MAX_REPO_SIZE_MB", 50),
        MAX_ANALYZED_FILES=_int_env("MAX_ANALYZED_FILES", 600),
    )
