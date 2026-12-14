"""Configuration for Task 3 Meeting-to-Scope."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    primary_model: str = os.getenv("CLAUDE_PRIMARY_MODEL", "claude-sonnet-4-5-20250929")
    fast_model: str = os.getenv("CLAUDE_FAST_MODEL", "claude-haiku-4-5-20251001")

    port: int = int(os.getenv("TASK3_PORT", "8003"))
    kb_api_url: str = os.getenv("KB_API_URL", "http://127.0.0.1:8001").rstrip("/")
    kb_api_key: str = os.getenv("KB_API_KEY", "").strip()
    kb_timeout_sec: float = float(os.getenv("KB_TIMEOUT_SEC", "10.0"))

    db_path: Path = ROOT_DIR / os.getenv("SCOPE_DB_PATH", "task3-meeting-to-scope/data/scope_builder.db")
    transcripts_dir: Path = ROOT_DIR / "task3-meeting-to-scope/transcripts"

    default_hourly_rate: float = float(os.getenv("DEFAULT_HOURLY_RATE", "100"))
    default_currency: str = os.getenv("DEFAULT_CURRENCY", "USD")


MODEL_PRICING_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-4-5-20250929": (3.00, 15.00),
    "claude-haiku-4-5-20251001": (0.80, 4.00),
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = MODEL_PRICING_PER_MTOK.get(model, (3.00, 15.00))
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 6)


settings = Settings()
