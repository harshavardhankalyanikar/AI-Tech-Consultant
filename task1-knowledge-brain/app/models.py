"""Pydantic API contracts for Task 1 Knowledge Brain."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class SourceCitation(BaseModel):
    article_id: str
    title: str
    url: str
    category: str = ""
    folder: str = ""
    section_heading: str = ""
    relevance: float = Field(ge=0.0, le=1.0)
    snippet: str = ""


class ImageCitation(BaseModel):
    image_id: str
    article_id: str
    article_title: str
    image_url: str
    local_url: str
    description: str
    nearby_text: str = ""
    uncertain: bool = False


class UsageMetrics(BaseModel):
    model: str
    mode: Literal["claude", "offline_extractive"]
    search_mode: Literal["vector", "keyword", "hybrid", "hybrid_rerank"]
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    retries: int = 0


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=15)
    search_mode: Literal["vector", "keyword", "hybrid", "hybrid_rerank"] = "hybrid"
    model: str | None = None
    include_images: bool = True
    auto_escalate: bool = True
    caller: str = "api"


class QueryResponse(BaseModel):
    request_id: str
    question: str
    answer: str
    status: Literal["answered", "insufficient_evidence"]
    sources: list[SourceCitation] = Field(default_factory=list)
    images: list[ImageCitation] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human: bool
    escalation_id: str | None = None
    uncertainty_notes: list[str] = Field(default_factory=list)
    usage: UsageMetrics


class IngestionRunRequest(BaseModel):
    mode: Literal["seed", "live"] = "seed"
    max_pages: int = Field(default=25, ge=1, le=500)
    resume: bool = True
    chunk_strategy: Literal["heading_aware", "fixed_window"] = "heading_aware"
    simulate_interrupt_after: int | None = Field(default=None, ge=1, le=500)


class IngestionStatusResponse(BaseModel):
    run_id: str | None = None
    mode: str | None = None
    status: str
    total_urls: int = 0
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    failed: int = 0
    active_articles: int = 0
    total_chunks: int = 0
    total_images: int = 0
    started_at: str | None = None
    finished_at: str | None = None
    last_error: str | None = None


class EscalationCreateRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    reason: str = Field(default="Insufficient evidence in knowledge base", max_length=500)
    caller: str = "manual"
    retrieved_snippets: list[str] = Field(default_factory=list)


class EscalationResolveRequest(BaseModel):
    expert_name: str = Field(..., min_length=1, max_length=120)
    answer: str = Field(..., min_length=1, max_length=5000)
    supporting_url: str = ""
    universal_fact: bool = True
    expires_days: int | None = Field(default=None, ge=1, le=3650)
    approve_for_retrieval: bool = True


class EscalationRecord(BaseModel):
    escalation_id: str
    question: str
    reason: str
    caller: str
    status: Literal["open", "resolved"]
    retrieved_snippets: list[str] = Field(default_factory=list)
    expert_name: str | None = None
    expert_answer: str | None = None
    supporting_url: str | None = None
    universal_fact: bool = True
    expires_at: str | None = None
    promoted_to_kb: bool = False
    created_at: str
    resolved_at: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "task1-knowledge-brain"
    active_articles: int
    total_chunks: int
    total_images: int
    open_escalations: int
    claude_configured: bool
