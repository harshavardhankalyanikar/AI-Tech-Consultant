"""Vector, Keyword (FTS5 BM25), Hybrid (RRF), and Reranked search engine."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from app.db import KnowledgeDB
from retrieval.embeddings import embed_texts


@dataclass
class SearchHit:
    chunk_id: str
    article_id: str
    article_title: str
    article_url: str
    category: str
    folder: str
    section_heading: str
    content: str
    image_ids: list[str]
    score: float
    vector_score: float = 0.0
    keyword_score: float = 0.0


def _query_terms(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "how", "can", "you", "your",
        "what", "where", "when", "does", "are", "from", "into", "about", "our", "have",
    }
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in stop}


def _cross_signal_rerank_score(query: str, hit: SearchHit) -> float:
    """Lightweight deterministic reranker combining RRF score, title/heading overlap,
    and exact phrase proximity."""
    q_terms = _query_terms(query)
    if not q_terms:
        return hit.score

    title_terms = _query_terms(f"{hit.article_title} {hit.section_heading}")
    body_terms = _query_terms(hit.content)
    title_overlap = len(q_terms & title_terms) / len(q_terms)
    body_overlap = len(q_terms & body_terms) / len(q_terms)
    exact_phrase_bonus = 0.12 if query.strip().lower() in hit.content.lower() else 0.0
    return round(min(1.0, 0.55 * hit.score + 0.25 * body_overlap + 0.20 * title_overlap + exact_phrase_bonus), 4)


async def search_knowledge(
    db: KnowledgeDB,
    query: str,
    top_k: int = 5,
    mode: Literal["vector", "keyword", "hybrid", "hybrid_rerank"] = "hybrid",
) -> list[SearchHit]:
    """Search active knowledge chunks using vector, keyword (FTS5), hybrid RRF, or reranking."""
    chunks = db.get_active_chunks()
    if not chunks:
        return []

    [q_vec_list], _ = await embed_texts([query])
    q_vec = np.asarray(q_vec_list, dtype=np.float32)

    # 1. Vector ranking
    vector_scored: list[tuple[dict[str, Any], float]] = []
    for ch in chunks:
        blob = ch.get("embedding_blob")
        if blob:
            c_vec = np.frombuffer(blob, dtype=np.float32)
            if c_vec.shape == q_vec.shape:
                sim = float(np.dot(q_vec, c_vec))
            else:
                sim = 0.0
        else:
            sim = 0.0
        vector_scored.append((ch, max(0.0, min(1.0, sim))))
    vector_scored.sort(key=lambda x: x[1], reverse=True)
    vector_rank = {ch["chunk_id"]: (rank, score) for rank, (ch, score) in enumerate(vector_scored, start=1)}

    # 2. Keyword FTS5 ranking
    fts_rows = db.fts_search(query, limit=max(20, top_k * 4))
    keyword_rank: dict[str, tuple[int, float]] = {}
    for rank, row in enumerate(fts_rows, start=1):
        # SQLite bm25() is negative (closer to -inf is better); map monotonically to (0, 1]
        raw_bm25 = abs(float(row.get("bm25_score") or 0.0))
        norm_kw = min(1.0, raw_bm25 / (raw_bm25 + 4.0) + 0.25)
        keyword_rank[row["chunk_id"]] = (rank, round(norm_kw, 4))

    # 3. Also check screenshot vision descriptions directly for image-heavy queries
    img_boost_by_article: dict[str, float] = {}
    q_terms = _query_terms(query)
    if q_terms:
        for img in db.get_active_images():
            desc_terms = _query_terms(f"{img.get('vision_description', '')} {img.get('alt_text', '')}")
            overlap = len(q_terms & desc_terms) / len(q_terms)
            if overlap > 0:
                aid = img["article_id"]
                img_boost_by_article[aid] = max(img_boost_by_article.get(aid, 0.0), overlap * 0.25)

    hits: list[SearchHit] = []
    rrf_k = 30.0
    max_rrf = (1.0 / (rrf_k + 1)) + (1.0 / (rrf_k + 1))

    for ch in chunks:
        cid = ch["chunk_id"]
        v_rank, v_score = vector_rank.get(cid, (999, 0.0))
        k_rank, k_score = keyword_rank.get(cid, (999, 0.0))

        if mode == "vector":
            score = v_score
        elif mode == "keyword":
            if cid not in keyword_rank:
                continue
            score = k_score
        else:
            rrf = (1.0 / (rrf_k + v_rank) if v_score > 0.05 else 0.0) + (
                1.0 / (rrf_k + k_rank) if cid in keyword_rank else 0.0
            )
            rrf_norm = min(1.0, rrf / max_rrf) if max_rrf > 0 else 0.0
            lexical_bonus = 0.0
            if q_terms:
                body_overlap = len(q_terms & _query_terms(f"{ch['article_title']} {ch['content']}")) / len(q_terms)
                lexical_bonus = 0.25 * body_overlap
            img_bonus = img_boost_by_article.get(ch["article_id"], 0.0)
            score = min(1.0, 0.45 * rrf_norm + 0.30 * v_score + lexical_bonus + img_bonus)

        hits.append(
            SearchHit(
                chunk_id=cid,
                article_id=ch["article_id"],
                article_title=ch["article_title"],
                article_url=ch["article_url"],
                category=ch.get("category", ""),
                folder=ch.get("folder", ""),
                section_heading=ch.get("section_heading", ""),
                content=ch["content"],
                image_ids=json.loads(ch.get("image_ids_json") or "[]"),
                score=round(score, 4),
                vector_score=round(v_score, 4),
                keyword_score=round(k_score, 4),
            )
        )

    if mode == "hybrid_rerank":
        hits.sort(key=lambda h: h.score, reverse=True)
        reranked = hits[: max(top_k * 3, 12)]
        for h in reranked:
            h.score = _cross_signal_rerank_score(query, h)
        reranked.sort(key=lambda h: h.score, reverse=True)
        return reranked[:top_k]

    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:top_k]
