"""SQLite + FTS5 + Vector storage layer for Task 1 Knowledge Brain."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class KnowledgeDB:
    """Persistent SQLite database supporting FTS5 keyword search, dense vectors,
    resumable crawl checkpoints, article version snapshots, and human escalations."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    article_id TEXT PRIMARY KEY,
                    url TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    folder TEXT NOT NULL DEFAULT '',
                    last_modified TEXT DEFAULT '',
                    content_hash TEXT NOT NULL,
                    normalized_markdown TEXT NOT NULL,
                    sections_json TEXT NOT NULL DEFAULT '[]',
                    version INTEGER NOT NULL DEFAULT 1,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS article_versions (
                    snapshot_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    article_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    title TEXT NOT NULL,
                    normalized_markdown TEXT NOT NULL,
                    sections_json TEXT NOT NULL,
                    active INTEGER NOT NULL,
                    captured_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS images (
                    image_id TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL,
                    image_url TEXT NOT NULL,
                    local_path TEXT NOT NULL DEFAULT '',
                    alt_text TEXT NOT NULL DEFAULT '',
                    section_heading TEXT NOT NULL DEFAULT '',
                    nearby_text TEXT NOT NULL DEFAULT '',
                    vision_description TEXT NOT NULL DEFAULT '',
                    vision_mode TEXT NOT NULL DEFAULT 'pending',
                    uncertain INTEGER NOT NULL DEFAULT 0,
                    embedding_blob BLOB,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (article_id) REFERENCES articles(article_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL,
                    article_title TEXT NOT NULL,
                    article_url TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    folder TEXT NOT NULL DEFAULT '',
                    section_heading TEXT NOT NULL DEFAULT '',
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    image_ids_json TEXT NOT NULL DEFAULT '[]',
                    strategy TEXT NOT NULL DEFAULT 'heading_aware',
                    embedding_blob BLOB,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (article_id) REFERENCES articles(article_id) ON DELETE CASCADE
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    article_title,
                    section_heading,
                    content,
                    tokenize = 'porter unicode61'
                );

                CREATE TABLE IF NOT EXISTS ingestion_runs (
                    run_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    total_urls INTEGER NOT NULL DEFAULT 0,
                    added INTEGER NOT NULL DEFAULT 0,
                    updated INTEGER NOT NULL DEFAULT 0,
                    unchanged INTEGER NOT NULL DEFAULT 0,
                    removed INTEGER NOT NULL DEFAULT 0,
                    failed INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    last_error TEXT
                );

                CREATE TABLE IF NOT EXISTS ingestion_manifest (
                    url TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL,
                    last_modified TEXT DEFAULT '',
                    content_hash TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT DEFAULT '',
                    last_run_id TEXT DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS escalations (
                    escalation_id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    caller TEXT NOT NULL DEFAULT 'api',
                    status TEXT NOT NULL DEFAULT 'open',
                    retrieved_snippets_json TEXT NOT NULL DEFAULT '[]',
                    expert_name TEXT,
                    expert_answer TEXT,
                    supporting_url TEXT,
                    universal_fact INTEGER NOT NULL DEFAULT 1,
                    expires_at TEXT,
                    promoted_to_kb INTEGER NOT NULL DEFAULT 0,
                    promoted_chunk_id TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT
                );
                """
            )

    def create_ingestion_run(self, mode: str, total_urls: int = 0) -> str:
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ingestion_runs (run_id, mode, status, total_urls, started_at)
                VALUES (?, ?, 'running', ?, ?)
                """,
                (run_id, mode, total_urls, utc_now_iso()),
            )
        return run_id

    def get_latest_interrupted_run(self, mode: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM ingestion_runs
                WHERE mode = ? AND status IN ('running', 'interrupted')
                ORDER BY started_at DESC LIMIT 1
                """,
                (mode,),
            ).fetchone()
            return dict(row) if row else None

    def update_ingestion_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [run_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE ingestion_runs SET {cols} WHERE run_id = ?", vals)

    def get_latest_ingestion_status(self) -> dict[str, Any]:
        with self.connect() as conn:
            run = conn.execute(
                "SELECT * FROM ingestion_runs ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            counts = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM articles WHERE active = 1) AS active_articles,
                    (SELECT COUNT(*) FROM chunks WHERE active = 1) AS total_chunks,
                    (SELECT COUNT(*) FROM images WHERE active = 1) AS total_images
                """
            ).fetchone()
            data = dict(run) if run else {"status": "idle", "total_urls": 0}
            data["active_articles"] = counts["active_articles"]
            data["total_chunks"] = counts["total_chunks"]
            data["total_images"] = counts["total_images"]
            return data

    def get_manifest_map(self) -> dict[str, dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM ingestion_manifest").fetchall()
            return {r["url"]: dict(r) for r in rows}

    def upsert_manifest_entry(
        self,
        url: str,
        article_id: str,
        last_modified: str,
        content_hash: str,
        status: str,
        attempts: int,
        last_error: str,
        run_id: str,
        active: bool = True,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ingestion_manifest (
                    url, article_id, last_modified, content_hash, status,
                    attempts, last_error, last_run_id, active, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    last_modified = excluded.last_modified,
                    content_hash = excluded.content_hash,
                    status = excluded.status,
                    attempts = excluded.attempts,
                    last_error = excluded.last_error,
                    last_run_id = excluded.last_run_id,
                    active = excluded.active,
                    updated_at = excluded.updated_at
                """,
                (
                    url,
                    article_id,
                    last_modified,
                    content_hash,
                    status,
                    attempts,
                    last_error,
                    run_id,
                    1 if active else 0,
                    utc_now_iso(),
                ),
            )

    def snapshot_article_for_rollback(self, run_id: str, article_id: str) -> None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE article_id = ?", (article_id,)
            ).fetchone()
            if not row:
                return
            conn.execute(
                """
                INSERT INTO article_versions (
                    snapshot_id, run_id, article_id, version, content_hash,
                    title, normalized_markdown, sections_json, active, captured_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"snap-{uuid.uuid4().hex[:12]}",
                    run_id,
                    row["article_id"],
                    row["version"],
                    row["content_hash"],
                    row["title"],
                    row["normalized_markdown"],
                    row["sections_json"],
                    row["active"],
                    utc_now_iso(),
                ),
            )

    def upsert_article_with_chunks_and_images(
        self,
        article: dict[str, Any],
        chunks: list[dict[str, Any]],
        images: list[dict[str, Any]],
        run_id: str,
    ) -> str:
        """Idempotently save article, chunks, FTS5 entries, and image records.
        Returns 'added', 'updated', or 'unchanged'."""
        now = utc_now_iso()
        article_id = article["article_id"]
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT content_hash, version, active FROM articles WHERE article_id = ?",
                (article_id,),
            ).fetchone()

            if existing and existing["content_hash"] == article["content_hash"] and existing["active"] == 1:
                return "unchanged"

            if existing:
                # Save rollback snapshot inside same logical flow
                prev = conn.execute(
                    "SELECT * FROM articles WHERE article_id = ?", (article_id,)
                ).fetchone()
                if prev:
                    conn.execute(
                        """
                        INSERT INTO article_versions (
                            snapshot_id, run_id, article_id, version, content_hash,
                            title, normalized_markdown, sections_json, active, captured_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"snap-{uuid.uuid4().hex[:12]}",
                            run_id,
                            prev["article_id"],
                            prev["version"],
                            prev["content_hash"],
                            prev["title"],
                            prev["normalized_markdown"],
                            prev["sections_json"],
                            prev["active"],
                            now,
                        ),
                    )
                new_version = existing["version"] + 1
                action = "updated"
            else:
                new_version = 1
                action = "added"

            conn.execute(
                """
                INSERT INTO articles (
                    article_id, url, title, category, folder, last_modified,
                    content_hash, normalized_markdown, sections_json, version, active,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(article_id) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    folder = excluded.folder,
                    last_modified = excluded.last_modified,
                    content_hash = excluded.content_hash,
                    normalized_markdown = excluded.normalized_markdown,
                    sections_json = excluded.sections_json,
                    version = excluded.version,
                    active = 1,
                    updated_at = excluded.updated_at
                """,
                (
                    article_id,
                    article["url"],
                    article["title"],
                    article.get("category", ""),
                    article.get("folder", ""),
                    article.get("last_modified", ""),
                    article["content_hash"],
                    article["normalized_markdown"],
                    json.dumps(article.get("sections", [])),
                    new_version,
                    now,
                    now,
                ),
            )

            # Remove stale chunks + FTS5 entries for this article before inserting fresh ones
            old_chunk_ids = [
                r["chunk_id"]
                for r in conn.execute(
                    "SELECT chunk_id FROM chunks WHERE article_id = ?", (article_id,)
                ).fetchall()
            ]
            for cid in old_chunk_ids:
                conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (cid,))
            conn.execute("DELETE FROM chunks WHERE article_id = ?", (article_id,))
            conn.execute("DELETE FROM images WHERE article_id = ?", (article_id,))

            for img in images:
                emb_blob = (
                    np.asarray(img["embedding"], dtype=np.float32).tobytes()
                    if img.get("embedding") is not None
                    else None
                )
                conn.execute(
                    """
                    INSERT INTO images (
                        image_id, article_id, image_url, local_path, alt_text,
                        section_heading, nearby_text, vision_description,
                        vision_mode, uncertain, embedding_blob, active, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        img["image_id"],
                        article_id,
                        img["image_url"],
                        img.get("local_path", ""),
                        img.get("alt_text", ""),
                        img.get("section_heading", ""),
                        img.get("nearby_text", ""),
                        img.get("vision_description", ""),
                        img.get("vision_mode", "fallback_metadata"),
                        1 if img.get("uncertain", False) else 0,
                        emb_blob,
                        now,
                    ),
                )

            for ch in chunks:
                emb_blob = (
                    np.asarray(ch["embedding"], dtype=np.float32).tobytes()
                    if ch.get("embedding") is not None
                    else None
                )
                conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, article_id, article_title, article_url,
                        category, folder, section_heading, chunk_index,
                        content, image_ids_json, strategy, embedding_blob, active, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        ch["chunk_id"],
                        article_id,
                        article["title"],
                        article["url"],
                        article.get("category", ""),
                        article.get("folder", ""),
                        ch.get("section_heading", ""),
                        ch["chunk_index"],
                        ch["content"],
                        json.dumps(ch.get("image_ids", [])),
                        ch.get("strategy", "heading_aware"),
                        emb_blob,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, article_title, section_heading, content)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        ch["chunk_id"],
                        article["title"],
                        ch.get("section_heading", ""),
                        ch["content"],
                    ),
                )
        return action

    def deactivate_article_by_url(self, url: str, run_id: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT article_id, active FROM articles WHERE url = ?", (url,)
            ).fetchone()
            if not row or row["active"] == 0:
                return False
            article_id = row["article_id"]
            conn.execute("UPDATE articles SET active = 0, updated_at = ? WHERE article_id = ?", (utc_now_iso(), article_id))
            conn.execute("UPDATE chunks SET active = 0 WHERE article_id = ?", (article_id,))
            conn.execute("UPDATE images SET active = 0 WHERE article_id = ?", (article_id,))
            cids = [
                r["chunk_id"]
                for r in conn.execute("SELECT chunk_id FROM chunks WHERE article_id = ?", (article_id,)).fetchall()
            ]
            for cid in cids:
                conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (cid,))
            conn.execute(
                "UPDATE ingestion_manifest SET active = 0, status = 'removed', last_run_id = ?, updated_at = ? WHERE url = ?",
                (run_id, utc_now_iso(), url),
            )
            return True

    def get_active_chunks(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.* FROM chunks c
                JOIN articles a ON a.article_id = c.article_id
                WHERE c.active = 1 AND a.active = 1
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def fts_search(self, query_text: str, limit: int = 20) -> list[dict[str, Any]]:
        tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in query_text).split() if len(t) > 1]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in tokens[:12])
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT f.chunk_id, bm25(chunks_fts) AS bm25_score, c.*
                FROM chunks_fts f
                JOIN chunks c ON c.chunk_id = f.chunk_id
                JOIN articles a ON a.article_id = c.article_id
                WHERE chunks_fts MATCH ? AND c.active = 1 AND a.active = 1
                ORDER BY bm25_score ASC
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_images_by_ids(self, image_ids: list[str]) -> list[dict[str, Any]]:
        if not image_ids:
            return []
        placeholders = ",".join("?" for _ in image_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT i.*, a.title AS article_title, a.url AS article_url
                FROM images i
                JOIN articles a ON a.article_id = i.article_id
                WHERE i.image_id IN ({placeholders}) AND i.active = 1 AND a.active = 1
                """,
                image_ids,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_active_images(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT i.*, a.title AS article_title, a.url AS article_url
                FROM images i
                JOIN articles a ON a.article_id = i.article_id
                WHERE i.active = 1 AND a.active = 1
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_image(self, image_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM images WHERE image_id = ?", (image_id,)).fetchone()
            return dict(row) if row else None

    def list_articles(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            where = "" if include_inactive else "WHERE active = 1"
            rows = conn.execute(
                f"SELECT article_id, url, title, category, folder, last_modified, content_hash, version, active, updated_at FROM articles {where} ORDER BY category, title"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_article(self, article_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM articles WHERE article_id = ?", (article_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            data["images"] = [
                dict(r)
                for r in conn.execute("SELECT * FROM images WHERE article_id = ?", (article_id,)).fetchall()
            ]
            data["chunks"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT chunk_id, section_heading, chunk_index, content, image_ids_json, strategy FROM chunks WHERE article_id = ? ORDER BY chunk_index",
                    (article_id,),
                ).fetchall()
            ]
            return data

    def create_escalation(
        self,
        question: str,
        reason: str,
        caller: str = "api",
        retrieved_snippets: list[str] | None = None,
    ) -> dict[str, Any]:
        escalation_id = f"esc-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        snippets = retrieved_snippets or []
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO escalations (
                    escalation_id, question, reason, caller, status,
                    retrieved_snippets_json, created_at
                )
                VALUES (?, ?, ?, ?, 'open', ?, ?)
                """,
                (escalation_id, question, reason, caller, json.dumps(snippets), now),
            )
        return self.get_escalation(escalation_id)  # type: ignore[return-value]

    def get_escalation(self, escalation_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM escalations WHERE escalation_id = ?", (escalation_id,)
            ).fetchone()
            return self._row_to_escalation(row) if row else None

    def list_escalations(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM escalations WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM escalations ORDER BY created_at DESC").fetchall()
            return [self._row_to_escalation(r) for r in rows]

    def resolve_escalation(
        self,
        escalation_id: str,
        expert_name: str,
        answer: str,
        supporting_url: str,
        universal_fact: bool,
        expires_days: int | None,
        approve_for_retrieval: bool,
        embedding_vec: list[float] | None = None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        expires_at = (now_dt + timedelta(days=expires_days)).isoformat() if expires_days else None
        promoted_chunk_id: str | None = None

        with self.connect() as conn:
            esc = conn.execute(
                "SELECT * FROM escalations WHERE escalation_id = ?", (escalation_id,)
            ).fetchone()
            if not esc:
                return None

            if approve_for_retrieval and universal_fact:
                expert_article_id = "expert-verified-kb"
                url = supporting_url.strip() or f"internal://expert-kb/{escalation_id}"
                # Ensure synthetic parent article exists for expert-verified knowledge
                conn.execute(
                    """
                    INSERT INTO articles (
                        article_id, url, title, category, folder, last_modified,
                        content_hash, normalized_markdown, sections_json, version, active,
                        created_at, updated_at
                    )
                    VALUES (?, 'internal://expert-kb', 'Verified Expert Knowledge Base', 'Expert Verified', 'Human Escalations', ?, 'expert-kb', 'Human-verified answers promoted from escalations.', '[]', 1, 1, ?, ?)
                    ON CONFLICT(article_id) DO NOTHING
                    """,
                    (expert_article_id, now, now, now),
                )
                promoted_chunk_id = f"expert-{escalation_id}"
                chunk_text = (
                    f"Expert Verified Answer ({expert_name}):\n"
                    f"Question: {esc['question']}\n"
                    f"Answer: {answer}\n"
                    + (f"Reference: {url}" if supporting_url else "")
                )
                emb_blob = (
                    np.asarray(embedding_vec, dtype=np.float32).tobytes()
                    if embedding_vec is not None
                    else None
                )
                conn.execute("DELETE FROM chunks WHERE chunk_id = ?", (promoted_chunk_id,))
                conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (promoted_chunk_id,))
                conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, article_id, article_title, article_url, category, folder,
                        section_heading, chunk_index, content, image_ids_json, strategy,
                        embedding_blob, active, updated_at
                    )
                    VALUES (?, ?, ?, ?, 'Expert Verified', 'Human Escalations', ?, 0, ?, '[]', 'expert_promoted', ?, 1, ?)
                    """,
                    (
                        promoted_chunk_id,
                        expert_article_id,
                        f"Expert Answer: {esc['question'][:60]}",
                        url,
                        "Human Escalation Resolution",
                        chunk_text,
                        emb_blob,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, article_title, section_heading, content)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        promoted_chunk_id,
                        f"Expert Answer: {esc['question'][:60]}",
                        "Human Escalation Resolution",
                        chunk_text,
                    ),
                )

            conn.execute(
                """
                UPDATE escalations SET
                    status = 'resolved',
                    expert_name = ?,
                    expert_answer = ?,
                    supporting_url = ?,
                    universal_fact = ?,
                    expires_at = ?,
                    promoted_to_kb = ?,
                    promoted_chunk_id = ?,
                    resolved_at = ?
                WHERE escalation_id = ?
                """,
                (
                    expert_name,
                    answer,
                    supporting_url,
                    1 if universal_fact else 0,
                    expires_at,
                    1 if promoted_chunk_id else 0,
                    promoted_chunk_id,
                    now,
                    escalation_id,
                ),
            )
        return self.get_escalation(escalation_id)

    def rollback_run(self, run_id: str) -> dict[str, int]:
        """Restore articles to the snapshot captured right before run_id modified them."""
        restored = 0
        with self.connect() as conn:
            snaps = conn.execute(
                "SELECT * FROM article_versions WHERE run_id = ?", (run_id,)
            ).fetchall()
            for snap in snaps:
                conn.execute(
                    """
                    UPDATE articles SET
                        version = ?, content_hash = ?, title = ?,
                        normalized_markdown = ?, sections_json = ?,
                        active = ?, updated_at = ?
                    WHERE article_id = ?
                    """,
                    (
                        snap["version"],
                        snap["content_hash"],
                        snap["title"],
                        snap["normalized_markdown"],
                        snap["sections_json"],
                        snap["active"],
                        utc_now_iso(),
                        snap["article_id"],
                    ),
                )
                restored += 1
        return {"restored_articles": restored}

    @staticmethod
    def _row_to_escalation(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "escalation_id": row["escalation_id"],
            "question": row["question"],
            "reason": row["reason"],
            "caller": row["caller"],
            "status": row["status"],
            "retrieved_snippets": json.loads(row["retrieved_snippets_json"] or "[]"),
            "expert_name": row["expert_name"],
            "expert_answer": row["expert_answer"],
            "supporting_url": row["supporting_url"],
            "universal_fact": bool(row["universal_fact"]),
            "expires_at": row["expires_at"],
            "promoted_to_kb": bool(row["promoted_to_kb"]),
            "created_at": row["created_at"],
            "resolved_at": row["resolved_at"],
        }
