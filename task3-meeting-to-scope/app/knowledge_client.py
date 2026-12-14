"""HTTP client consuming Task 1 Knowledge Brain API (never duplicates KB internals)."""

from __future__ import annotations

from typing import Any

import httpx

from app.config import settings


class KnowledgeBrainClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self.base_url = (base_url or settings.kb_api_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.kb_api_key
        self.timeout_sec = timeout_sec or settings.kb_timeout_sec

    async def query(self, question: str, caller: str = "task3-meeting-to-scope") -> dict[str, Any]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key

        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                    resp = await client.post(
                        f"{self.base_url}/query",
                        headers=headers,
                        json={
                            "question": question,
                            "top_k": 5,
                            "search_mode": "hybrid_rerank",
                            "auto_escalate": True,
                            "caller": caller,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    data["ok"] = True
                    return data
            except Exception as exc:
                if attempt == 1:
                    return {
                        "ok": False,
                        "status": "unavailable",
                        "answer": f"Knowledge Brain API unavailable ({type(exc).__name__}).",
                        "sources": [],
                        "confidence": 0.0,
                        "needs_human": True,
                        "escalation_id": None,
                    }
        return {"ok": False, "status": "unavailable", "sources": [], "confidence": 0.0, "needs_human": True}
