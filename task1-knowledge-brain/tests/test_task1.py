"""Automated tests for Task 1 Knowledge Brain."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TASK1_DIR = Path(__file__).resolve().parents[1]
if str(TASK1_DIR) not in sys.path:
    sys.path.insert(0, str(TASK1_DIR))

from app.db import KnowledgeDB
from app.models import QueryRequest
from app.qa import answer_question
from data.seed_articles import SEED_ARTICLES, SeedArticle
from ingestion.crawler import run_ingestion
from ingestion.sitemap import SitemapEntry, diff_sitemap_against_manifest, parse_sitemap_xml
from retrieval.chunker import chunk_article


def test_sitemap_xml_parsing_and_dedup() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://support.brilliantdirectories.com/a1</loc><lastmod>2026-10-01</lastmod></url>
      <url><loc>https://support.brilliantdirectories.com/a1</loc><lastmod>2026-10-01</lastmod></url>
      <url><loc>not-a-valid-url</loc></url>
      <url><loc>https://support.brilliantdirectories.com/a2</loc><lastmod>2026-10-02</lastmod></url>
    </urlset>"""
    entries, nested = parse_sitemap_xml(xml)
    assert nested == []
    assert len(entries) == 2
    assert entries[0].url == "https://support.brilliantdirectories.com/a1"


def test_sitemap_diff_detects_added_updated_removed() -> None:
    manifest = {
        "https://example.com/unchanged": {"last_modified": "2026-10-01", "status": "completed", "active": 1},
        "https://example.com/updated": {"last_modified": "2026-10-01", "status": "completed", "active": 1},
        "https://example.com/removed": {"last_modified": "2026-10-01", "status": "completed", "active": 1},
    }
    entries = [
        SitemapEntry(url="https://example.com/unchanged", last_modified="2026-10-01", article_id="1"),
        SitemapEntry(url="https://example.com/updated", last_modified="2026-10-05", article_id="2"),
        SitemapEntry(url="https://example.com/added", last_modified="2026-10-06", article_id="3"),
    ]
    diff = diff_sitemap_against_manifest(entries, manifest)
    assert [e.url for e in diff.added] == ["https://example.com/added"]
    assert [e.url for e in diff.updated] == ["https://example.com/updated"]
    assert [e.url for e in diff.unchanged] == ["https://example.com/unchanged"]
    assert diff.removed_urls == ["https://example.com/removed"]


def test_table_chunking_preserves_headers() -> None:
    table_md = (
        "| ColA | ColB |\n| --- | --- |\n"
        + "\n".join(f"| row-{i}-alpha-value | row-{i}-beta-value |" for i in range(25))
    )
    chunks = chunk_article(
        article_id="art-table",
        title="Table Test",
        url="https://example.com/table",
        category="Test",
        folder="Tables",
        sections=[{"heading": "Matrix", "level": 2, "content": table_md, "image_ids": []}],
        image_descriptions_by_id={},
        strategy="heading_aware",
        max_chars=400,
        overlap_chars=0,
    )
    assert len(chunks) >= 2
    for ch in chunks:
        assert "| ColA | ColB |" in ch["content"]


@pytest.mark.asyncio
async def test_resumable_crawl_idempotency_removal_and_escalation(tmp_path: Path) -> None:
    db = KnowledgeDB(tmp_path / "test_kb.db")

    # 1. Simulate interrupted ingestion after 5 pages
    res_partial = await run_ingestion(db, mode="seed", max_pages=15, resume=False, simulate_interrupt_after=5)
    assert res_partial["status"] == "interrupted"
    assert res_partial["added"] == 5

    # 2. Resume ingestion -> finishes remaining 10 pages without duplicating the first 5
    res_full = await run_ingestion(db, mode="seed", max_pages=15, resume=True)
    assert res_full["status"] == "completed"
    assert res_full["active_articles"] == len(SEED_ARTICLES)

    # 3. Re-run unchanged -> 0 added, 0 updated
    res_idempotent = await run_ingestion(db, mode="seed", max_pages=15, resume=True)
    assert res_idempotent["added"] == 0
    assert res_idempotent["updated"] == 0

    # 4. Screenshot-only query finds label inside SVG screenshot
    q_img = await answer_question(
        db,
        QueryRequest(question="What button text activates live payments in Stripe gateway setup?", auto_escalate=False),
    )
    assert q_img.status == "answered"
    assert "Connect Live Stripe Account" in q_img.answer
    assert len(q_img.images) >= 1

    # 5. Unanswerable query abstains & creates escalation -> expert resolves -> becomes searchable
    q_unknown = await answer_question(
        db,
        QueryRequest(question="What is the exact price of Quantum Enterprise Platinum module in Mars credits?", auto_escalate=True),
    )
    assert q_unknown.status == "insufficient_evidence"
    assert q_unknown.needs_human is True
    assert q_unknown.escalation_id is not None

    from retrieval.embeddings import embed_texts

    expert_answer = "Quantum Enterprise Platinum module is a deprecated internal code name and is not sold."
    [vec], _ = await embed_texts([f"Question: {q_unknown.question}\nAnswer: {expert_answer}"])
    resolved = db.resolve_escalation(
        escalation_id=q_unknown.escalation_id,
        expert_name="Senior Solutions Architect",
        answer=expert_answer,
        supporting_url="https://support.brilliantdirectories.com/expert/quantum",
        universal_fact=True,
        expires_days=90,
        approve_for_retrieval=True,
        embedding_vec=vec,
    )
    assert resolved is not None and resolved["promoted_to_kb"] is True

    # 6. Removed article disappears from active results
    removed_article = SEED_ARTICLES[-1]
    removed_id = SitemapEntry.make_article_id(removed_article.url)
    subset = list(SEED_ARTICLES[:-1])
    res_removed = await run_ingestion(db, mode="seed", max_pages=15, resume=False, custom_seed_articles=subset)
    assert res_removed["removed"] == 1
    assert db.get_article(removed_id)["active"] == 0  # type: ignore[index]
    q_removed = await answer_question(
        db,
        QueryRequest(question="How do I enable Global Page Caching and Automatic WebP Image Compression?", auto_escalate=False),
    )
    assert all(removed_article.url not in s.url for s in q_removed.sources)


def test_fastapi_endpoints_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod

    test_db = KnowledgeDB(tmp_path / "api_smoke.db")
    monkeypatch.setattr(main_mod, "db", test_db)

    with TestClient(main_mod.app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["active_articles"] == len(SEED_ARTICLES)

        q = client.post("/query", json={"question": "How do I upload a website logo?"})
        assert q.status_code == 200
        body = q.json()
        assert body["status"] == "answered"
        assert len(body["sources"]) >= 1

        # Test escalation creation & resolution with short answer (no 422)
        q_unk = client.post("/query", json={"question": "What is the secret Mars pricing tier?"})
        assert q_unk.status_code == 200
        esc_id = q_unk.json()["escalation_id"]
        assert esc_id
        res_esc = client.post(
            f"/escalations/{esc_id}/resolve",
            json={
                "expert_name": "Senior Consultant",
                "answer": "None",
                "universal_fact": True,
                "approve_for_retrieval": True,
            },
        )
        assert res_esc.status_code == 200
        assert res_esc.json()["status"] == "resolved"
