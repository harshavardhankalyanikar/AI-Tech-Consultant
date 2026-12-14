"""Daily scheduled incremental refresh and rollback helpers for Task 1 Knowledge Brain."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from app.config import settings
from app.db import KnowledgeDB
from ingestion.crawler import run_ingestion

logger = logging.getLogger("knowledge_brain.scheduler")


async def run_daily_incremental_check(
    db: KnowledgeDB,
    mode: Literal["seed", "live"] = "seed",
    max_pages: int = 100,
) -> dict[str, Any]:
    """Run incremental sitemap comparison to add, update, or deactivate articles."""
    logger.info("Running daily incremental knowledge refresh (mode=%s)", mode)
    return await run_ingestion(
        db=db,
        mode=mode,
        max_pages=max_pages,
        resume=True,
        chunk_strategy="heading_aware",
    )


async def daily_scheduler_loop(db: KnowledgeDB, stop_event: asyncio.Event) -> None:
    """Background loop checking for knowledge updates once every 24 hours."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.daily_refresh_interval_sec)
        except asyncio.TimeoutError:
            try:
                await run_daily_incremental_check(db, mode="live", max_pages=100)
            except Exception as exc:
                logger.warning("Scheduled daily live refresh failed safely: %s", exc)
