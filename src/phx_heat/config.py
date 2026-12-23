"""Settings read from environment variables, or from .env on your laptop."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    eia_api_key: str = field(repr=False)  # keep the key out of logs


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    key = os.getenv("EIA_API_KEY", "").strip()
    if not key:
        raise RuntimeError("EIA_API_KEY is missing. Add it to .env (see .env.example).")
    return Settings(eia_api_key=key)
