"""Configuration for Task 1 Knowledge Brain."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    voyage_api_key: str = os.getenv("VOYAGE_API_KEY", "").strip()

    primary_model: str = os.getenv("CLAUDE_PRIMARY_MODEL", "claude-sonnet-4-5-20250929")
    fast_model: str = os.getenv("CLAUDE_FAST_MODEL", "claude-haiku-4-5-20251001")

    port: int = int(os.getenv("TASK1_PORT", "8001"))
    db_path: Path = ROOT_DIR / os.getenv("KB_DB_PATH", "task1-knowledge-brain/data/knowledge_brain.db")
    images_dir: Path = ROOT_DIR / "task1-knowledge-brain/data/images"

    sitemap_url: str = os.getenv(
        "KB_SITEMAP_URL",
        "https://support.brilliantdirectories.com/support/sitemap.xml",
    )
    crawl_delay_sec: float = float(os.getenv("KB_CRAWL_DELAY_SEC", "0.5"))
    max_concurrency: int = int(os.getenv("KB_MAX_CONCURRENCY", "3"))
    request_timeout_sec: float = float(os.getenv("KB_REQUEST_TIMEOUT_SEC", "15.0"))
    api_key: str = os.getenv("KB_API_KEY", "").strip()

    # Retrieval and abstention tuning
    default_top_k: int = 5
    abstention_threshold: float = 0.24
    daily_refresh_interval_sec: int = 86400


MODEL_PRICING_PER_MTOK: dict[str, tuple[float, float]] = {
    # (input USD per 1M tokens, output USD per 1M tokens)
    "claude-sonnet-4-5-20250929": (3.00, 15.00),
    "claude-haiku-4-5-20251001": (0.80, 4.00),
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate Anthropic token cost in USD using configured rate card."""
    in_rate, out_rate = MODEL_PRICING_PER_MTOK.get(model, (3.00, 15.00))
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 6)


settings = Settings()
