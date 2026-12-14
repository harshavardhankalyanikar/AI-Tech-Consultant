"""Pluggable embedding generator (OpenAI/Voyage API or deterministic local semantic vectors)."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Sequence

import httpx
import numpy as np

from app.config import settings

LOCAL_EMBED_DIM = 384

# Light synonym / domain expansion so local semantic vectors capture related product terms
DOMAIN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "refund": ("chargeback", "reimburse", "credit", "cancel", "billing"),
    "cancel": ("terminate", "unsubscribe", "close", "downgrade", "refund"),
    "logo": ("branding", "header", "image", "favicon", "design"),
    "payment": ("stripe", "paypal", "gateway", "checkout", "billing", "invoice", "transaction"),
    "search": ("filter", "facet", "keyword", "radius", "location", "results"),
    "webhook": ("api", "zapier", "automation", "event", "callback"),
    "email": ("smtp", "notification", "template", "deliverability", "spf", "dkim"),
    "mobile": ("responsive", "viewport", "layout", "phone", "css"),
    "domain": ("ssl", "dns", "cname", "https", "certificate"),
    "member": ("listing", "signup", "profile", "subscription", "plan"),
}


def _tokenize_with_subwords(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    tokens: list[str] = []
    for w in words:
        tokens.append(w)
        # Add domain synonym signals at lower weight via repeated markers
        if w in DOMAIN_SYNONYMS:
            tokens.extend(DOMAIN_SYNONYMS[w])
        if len(w) >= 5:
            # Character 4-grams capture morphology/typos (e.g., configure/configuration)
            for i in range(len(w) - 3):
                tokens.append(f"~{w[i:i+4]}")
    return tokens


def local_semantic_embedding(text: str, dim: int = LOCAL_EMBED_DIM) -> list[float]:
    """Deterministic 384-dim L2-normalized semantic feature-hashing vector.
    Zero network dependency, fast, and supports cosine similarity."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = _tokenize_with_subwords(text)
    if not tokens:
        return vec.tolist()

    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        weight = 0.35 if tok.startswith("~") else 1.0
        vec[idx] += sign * weight

    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= norm
    return vec.tolist()


async def embed_texts(texts: Sequence[str]) -> tuple[list[list[float]], str]:
    """Generate embeddings via configured external API or local semantic embedder.
    Returns (vectors, provider_name)."""
    if not texts:
        return [], "none"

    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": "text-embedding-3-small", "input": list(texts)},
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                vecs = [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
                return vecs, "openai:text-embedding-3-small"
        except Exception:
            pass

    if settings.voyage_api_key:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.voyageai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
                    json={"model": "voyage-3-lite", "input": list(texts)},
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                vecs = [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
                return vecs, "voyage:voyage-3-lite"
        except Exception:
            pass

    return [local_semantic_embedding(t) for t in texts], "local:semantic-hash-384"


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if a.shape != b.shape or a.size == 0:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    val = float(np.dot(a, b) / denom)
    return max(0.0, min(1.0, (val + 1.0) / 2.0 if val < 0 else val))
