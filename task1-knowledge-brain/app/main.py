"""FastAPI entrypoint for Task 1: The Knowledge Brain."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import settings
from app.db import KnowledgeDB
from app.models import (
    EscalationCreateRequest,
    EscalationRecord,
    EscalationResolveRequest,
    HealthResponse,
    IngestionRunRequest,
    IngestionStatusResponse,
    QueryRequest,
    QueryResponse,
)
from app.qa import answer_question
from ingestion.crawler import run_ingestion
from ingestion.scheduler import daily_scheduler_loop, run_daily_incremental_check
from retrieval.embeddings import embed_texts

db = KnowledgeDB(settings.db_path)


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Add the curated seed set on every boot without deactivating a persisted live crawl.
    # This keeps downstream Tasks 2 & 3 reproducible even when the KB database already
    # contains articles from a previous live sitemap ingestion.
    await run_ingestion(
        db=db,
        mode="seed",
        max_pages=25,
        resume=False,
        deactivate_removed=False,
    )

    stop_event = asyncio.Event()
    scheduler_task = asyncio.create_task(daily_scheduler_loop(db, stop_event))
    try:
        yield
    finally:
        stop_event.set()
        scheduler_task.cancel()


app = FastAPI(
    title="AI Tech Consultant — Task 1: Knowledge Brain API",
    version="1.0.0",
    description=(
        "Shared multimodal RAG service ingesting Brilliant Directories help articles & screenshots, "
        "answering product questions with citations, and escalating unknown questions to human experts."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    st = db.get_latest_ingestion_status()
    open_esc = len(db.list_escalations(status="open"))
    return HealthResponse(
        status="ok",
        active_articles=st.get("active_articles", 0),
        total_chunks=st.get("total_chunks", 0),
        total_images=st.get("total_images", 0),
        open_escalations=open_esc,
        claude_configured=bool(settings.anthropic_api_key),
    )


@app.post("/query", response_model=QueryResponse, dependencies=[Depends(verify_api_key)])
async def query_knowledge(req: QueryRequest) -> QueryResponse:
    return await answer_question(db, req)


@app.post("/ingestion/run", response_model=IngestionStatusResponse, dependencies=[Depends(verify_api_key)])
async def trigger_ingestion(req: IngestionRunRequest) -> IngestionStatusResponse:
    res = await run_ingestion(
        db=db,
        mode=req.mode,
        max_pages=req.max_pages,
        resume=req.resume,
        chunk_strategy=req.chunk_strategy,
        simulate_interrupt_after=req.simulate_interrupt_after,
    )
    return IngestionStatusResponse(**res)


@app.get("/ingestion/status", response_model=IngestionStatusResponse)
def ingestion_status() -> IngestionStatusResponse:
    res = db.get_latest_ingestion_status()
    return IngestionStatusResponse(**res)


@app.post("/ingestion/daily-check", response_model=IngestionStatusResponse, dependencies=[Depends(verify_api_key)])
async def daily_check(mode: str = "seed", max_pages: int = 100) -> IngestionStatusResponse:
    chosen_mode = "live" if mode == "live" else "seed"
    res = await run_daily_incremental_check(db, mode=chosen_mode, max_pages=max_pages)
    return IngestionStatusResponse(**res)


@app.post("/ingestion/rollback/{run_id}", dependencies=[Depends(verify_api_key)])
def rollback_ingestion(run_id: str) -> dict[str, Any]:
    return db.rollback_run(run_id)


@app.get("/articles")
def list_articles(include_inactive: bool = False) -> list[dict[str, Any]]:
    return db.list_articles(include_inactive=include_inactive)


@app.get("/articles/{article_id}")
def get_article(article_id: str) -> dict[str, Any]:
    art = db.get_article(article_id)
    if not art:
        raise HTTPException(status_code=404, detail="Article not found")
    return art


@app.get("/images/{image_id}")
def get_image_asset(image_id: str):
    img = db.get_image(image_id)
    if not img or not img.get("local_path"):
        raise HTTPException(status_code=404, detail="Image not found")
    path = Path(img["local_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Image file missing on disk")
    media_type = "image/svg+xml" if path.suffix == ".svg" else f"image/{path.suffix.lstrip('.')}"
    return FileResponse(path, media_type=media_type)


@app.get("/escalations", response_model=list[EscalationRecord])
def list_escalations(status: str | None = None) -> list[EscalationRecord]:
    return [EscalationRecord(**r) for r in db.list_escalations(status=status)]


@app.post("/escalations", response_model=EscalationRecord, dependencies=[Depends(verify_api_key)])
def create_escalation(req: EscalationCreateRequest) -> EscalationRecord:
    rec = db.create_escalation(
        question=req.question,
        reason=req.reason,
        caller=req.caller,
        retrieved_snippets=req.retrieved_snippets,
    )
    return EscalationRecord(**rec)


@app.post("/escalations/{escalation_id}/resolve", response_model=EscalationRecord, dependencies=[Depends(verify_api_key)])
async def resolve_escalation(escalation_id: str, req: EscalationResolveRequest) -> EscalationRecord:
    esc = db.get_escalation(escalation_id)
    if not esc:
        raise HTTPException(status_code=404, detail="Escalation not found")
    vec = None
    if req.approve_for_retrieval and req.universal_fact:
        [vec], _ = await embed_texts([f"Question: {esc['question']}\nAnswer: {req.answer}"])
    updated = db.resolve_escalation(
        escalation_id=escalation_id,
        expert_name=req.expert_name,
        answer=req.answer,
        supporting_url=req.supporting_url,
        universal_fact=req.universal_fact,
        expires_days=req.expires_days,
        approve_for_retrieval=req.approve_for_retrieval,
        embedding_vec=vec,
    )
    assert updated is not None
    return EscalationRecord(**updated)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=settings.port, reload=False)
