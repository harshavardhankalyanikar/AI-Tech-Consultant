"""Polite, rate-limited, checkpointed, resumable crawler for Task 1 Knowledge Brain."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

import httpx

from app.config import settings
from app.db import KnowledgeDB
from data.seed_articles import SEED_ARTICLES, SeedArticle
from ingestion.parser import parse_article_html
from ingestion.sitemap import (
    SitemapEntry,
    diff_sitemap_against_manifest,
    fetch_sitemap_entries,
)
from multimodal.image_processor import describe_image, fetch_or_load_image, format_image_record
from retrieval.chunker import chunk_article
from retrieval.embeddings import embed_texts


RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


async def _fetch_with_backoff(
    client: httpx.AsyncClient,
    url: str,
    max_retries: int = 3,
    base_delay: float = 0.6,
) -> tuple[str, int]:
    """Fetch URL with exponential backoff on transient failures.
    Returns (html_text, attempts)."""
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = await client.get(url)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                raise httpx.HTTPStatusError(
                    f"Transient HTTP {resp.status_code}",
                    request=resp.request,
                    response=resp,
                )
            resp.raise_for_status()
            return resp.text, attempt
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in RETRYABLE_STATUS_CODES:
                raise
            if attempt < max_retries:
                await asyncio.sleep(base_delay * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


async def _process_parsed_article(
    db: KnowledgeDB,
    parsed: Any,
    seed_images: dict[str, Any] | None,
    chunk_strategy: Literal["heading_aware", "fixed_window"],
    run_id: str,
) -> str:
    """Process screenshots, chunk article, generate embeddings, and store idempotently."""
    image_records: list[dict[str, Any]] = []
    image_desc_map: dict[str, str] = {}

    for img in parsed.images:
        override_bytes = None
        if seed_images and img.image_url in seed_images:
            override_bytes = seed_images[img.image_url].svg_bytes
        local_path, media_type, img_bytes = await fetch_or_load_image(
            img,
            settings.images_dir,
            local_override_bytes=override_bytes,
            local_override_ext=".svg",
        )
        desc, vision_mode, uncertain = await describe_image(
            img,
            article_title=parsed.title,
            local_path=local_path,
            media_type=media_type,
            image_bytes=img_bytes,
        )
        image_desc_map[img.image_id] = desc
        [img_vec], _ = await embed_texts([f"{parsed.title} {img.section_heading} {desc}"])
        image_records.append(
            format_image_record(
                img,
                local_path=local_path,
                description=desc,
                vision_mode=vision_mode,
                uncertain=uncertain,
                embedding=img_vec,
            )
        )

    chunks = chunk_article(
        article_id=parsed.article_id,
        title=parsed.title,
        url=parsed.url,
        category=parsed.category,
        folder=parsed.folder,
        sections=parsed.sections,
        image_descriptions_by_id=image_desc_map,
        strategy=chunk_strategy,
    )
    if chunks:
        vecs, _ = await embed_texts([c["content"] for c in chunks])
        for c, v in zip(chunks, vecs):
            c["embedding"] = v

    article_dict = {
        "article_id": parsed.article_id,
        "url": parsed.url,
        "title": parsed.title,
        "category": parsed.category,
        "folder": parsed.folder,
        "last_modified": parsed.last_modified,
        "content_hash": parsed.content_hash,
        "normalized_markdown": parsed.normalized_markdown,
        "sections": parsed.sections,
    }
    return db.upsert_article_with_chunks_and_images(
        article=article_dict,
        chunks=chunks,
        images=image_records,
        run_id=run_id,
    )


async def run_ingestion(
    db: KnowledgeDB,
    mode: Literal["seed", "live"] = "seed",
    max_pages: int = 25,
    resume: bool = True,
    chunk_strategy: Literal["heading_aware", "fixed_window"] = "heading_aware",
    simulate_interrupt_after: int | None = None,
    custom_seed_articles: list[SeedArticle] | None = None,
    deactivate_removed: bool = True,
) -> dict[str, Any]:
    """Run polite, checkpointed, resumable ingestion in either 'seed' or 'live' mode."""
    manifest = db.get_manifest_map()
    interrupted = db.get_latest_interrupted_run(mode) if resume else None

    if mode == "seed":
        source_articles = (custom_seed_articles if custom_seed_articles is not None else SEED_ARTICLES)[:max_pages]
        entries = [
            SitemapEntry(
                url=a.url,
                last_modified=a.last_modified,
                article_id=SitemapEntry.make_article_id(a.url),
            )
            for a in source_articles
        ]
        seed_by_url = {a.url: a for a in source_articles}
    else:
        entries = await fetch_sitemap_entries(
            settings.sitemap_url,
            timeout_sec=settings.request_timeout_sec,
            max_pages=max_pages,
        )
        seed_by_url = {}

    diff = diff_sitemap_against_manifest(entries, manifest)

    if interrupted and resume:
        run_id = interrupted["run_id"]
        # Resume: skip entries already marked completed in this run/manifest with matching last_modified
        to_process = [
            e
            for e in (diff.added + diff.updated)
            if not (
                manifest.get(e.url, {}).get("status") == "completed"
                and manifest.get(e.url, {}).get("last_modified", "") == e.last_modified
            )
        ]
        added_count = int(interrupted.get("added", 0))
        updated_count = int(interrupted.get("updated", 0))
        unchanged_count = len(diff.unchanged)
        removed_count = int(interrupted.get("removed", 0))
        failed_count = int(interrupted.get("failed", 0))
        db.update_ingestion_run(run_id, status="running", total_urls=len(entries))
    else:
        run_id = db.create_ingestion_run(mode=mode, total_urls=len(entries))
        to_process = diff.added + diff.updated
        added_count = 0
        updated_count = 0
        unchanged_count = len(diff.unchanged)
        removed_count = 0
        failed_count = 0

    # Deactivate removed articles first
    if deactivate_removed:
        for rem_url in diff.removed_urls:
            if db.deactivate_article_by_url(rem_url, run_id=run_id):
                removed_count += 1

    # Seed pending manifest entries for items queued
    for e in to_process:
        prev = manifest.get(e.url, {})
        if prev.get("status") != "completed":
            db.upsert_manifest_entry(
                url=e.url,
                article_id=e.article_id,
                last_modified=e.last_modified,
                content_hash=prev.get("content_hash", ""),
                status="pending",
                attempts=int(prev.get("attempts", 0)),
                last_error="",
                run_id=run_id,
                active=True,
            )

    semaphore = asyncio.Semaphore(max(1, settings.max_concurrency))
    processed_in_batch = 0
    interrupted_early = False

    async with httpx.AsyncClient(
        timeout=settings.request_timeout_sec,
        headers={"User-Agent": "AI-Tech-Consultant-KnowledgeBrain/1.0 (+polite-capstone-crawler)"},
        follow_redirects=True,
    ) as client:
        for entry in to_process:
            if simulate_interrupt_after is not None and processed_in_batch >= simulate_interrupt_after:
                interrupted_early = True
                break

            async with semaphore:
                prev_attempts = int(manifest.get(entry.url, {}).get("attempts", 0))
                try:
                    if mode == "seed":
                        seed_art = seed_by_url[entry.url]
                        html = seed_art.html
                        attempts = 1
                        parsed = parse_article_html(
                            article_id=entry.article_id,
                            url=entry.url,
                            html=html,
                            last_modified=entry.last_modified,
                            default_category=seed_art.category,
                            default_folder=seed_art.folder,
                        )
                        seed_imgs = seed_art.images
                    else:
                        html, attempts = await _fetch_with_backoff(client, entry.url)
                        parsed = parse_article_html(
                            article_id=entry.article_id,
                            url=entry.url,
                            html=html,
                            last_modified=entry.last_modified,
                        )
                        seed_imgs = None
                        if settings.crawl_delay_sec > 0:
                            await asyncio.sleep(settings.crawl_delay_sec)

                    outcome = await _process_parsed_article(
                        db=db,
                        parsed=parsed,
                        seed_images=seed_imgs,
                        chunk_strategy=chunk_strategy,
                        run_id=run_id,
                    )
                    if outcome == "added":
                        added_count += 1
                    elif outcome == "updated":
                        updated_count += 1
                    else:
                        unchanged_count += 1

                    db.upsert_manifest_entry(
                        url=entry.url,
                        article_id=entry.article_id,
                        last_modified=entry.last_modified,
                        content_hash=parsed.content_hash,
                        status="completed",
                        attempts=prev_attempts + attempts,
                        last_error="",
                        run_id=run_id,
                        active=True,
                    )
                except Exception as exc:
                    # Failure isolation: log failure & continue remaining pages
                    failed_count += 1
                    db.upsert_manifest_entry(
                        url=entry.url,
                        article_id=entry.article_id,
                        last_modified=entry.last_modified,
                        content_hash="",
                        status="failed",
                        attempts=prev_attempts + 1,
                        last_error=f"{type(exc).__name__}: {exc}",
                        run_id=run_id,
                        active=True,
                    )
                processed_in_batch += 1
                db.update_ingestion_run(
                    run_id,
                    added=added_count,
                    updated=updated_count,
                    unchanged=unchanged_count,
                    removed=removed_count,
                    failed=failed_count,
                )

    final_status = "interrupted" if interrupted_early else "completed"
    db.update_ingestion_run(
        run_id,
        status=final_status,
        added=added_count,
        updated=updated_count,
        unchanged=unchanged_count,
        removed=removed_count,
        failed=failed_count,
        finished_at=None if interrupted_early else db.get_latest_ingestion_status().get("started_at"),
    )
    if not interrupted_early:
        from app.db import utc_now_iso

        db.update_ingestion_run(run_id, finished_at=utc_now_iso())

    status = db.get_latest_ingestion_status()
    status["run_id"] = run_id
    status["status"] = final_status
    return status
