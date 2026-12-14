"""FastAPI entrypoint for Task 3: Meeting to Scope of Work."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from agents.orchestrator import process_meeting_transcript
from app.config import settings
from app.db import ScopeDB
from app.knowledge_client import KnowledgeBrainClient
from app.models import ApproveRevisionRequest, ProcessTranscriptRequest, SendProposalRequest

db = ScopeDB(settings.db_path)
kb_client = KnowledgeBrainClient()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure projects DB is initialized cleanly
    yield


app = FastAPI(
    title="AI Tech Consultant — Task 3: Meeting to Scope of Work",
    version="1.0.0",
    description=(
        "Multi-agent system turning client transcripts into structured scopes, "
        "Task 1 feasibility checks, Low/Likely/High hour estimates, follow-up diffs, "
        "and human-approved proposals."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    projects = db.list_projects()
    return {
        "status": "ok",
        "service": "task3-meeting-to-scope",
        "projects_count": len(projects),
        "kb_api_url": settings.kb_api_url,
        "claude_configured": bool(settings.anthropic_api_key),
    }


@app.get("/transcripts/samples")
def list_sample_transcripts() -> list[dict[str, str]]:
    samples = []
    if settings.transcripts_dir.exists():
        for path in sorted(settings.transcripts_dir.glob("*.txt")):
            samples.append(
                {
                    "filename": path.name,
                    "content": path.read_text(encoding="utf-8"),
                }
            )
    return samples


@app.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    return db.list_projects()


@app.post("/projects/process")
async def process_transcript(req: ProcessTranscriptRequest) -> dict[str, Any]:
    return await process_meeting_transcript(db, kb_client, req)


@app.post("/projects/{project_id}/revisions/{revision_id}/approve")
def approve_revision(project_id: str, revision_id: str, req: ApproveRevisionRequest) -> dict[str, Any]:
    updated = db.approve_revision(
        project_id=project_id,
        revision_id=revision_id,
        reviewer_name=req.reviewer_name,
        notes=req.notes,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Project or revision not found")
    return updated


@app.post("/projects/{project_id}/revisions/{revision_id}/send")
def send_proposal(project_id: str, revision_id: str, req: SendProposalRequest) -> dict[str, Any]:
    rev = db.get_revision(revision_id)
    if not rev or rev["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Project or revision not found")
    if rev["approval_status"] != "approved":
        raise HTTPException(
            status_code=403,
            detail="Human approval required: unapproved proposals cannot be sent to the client.",
        )
    updated = db.mark_revision_sent(project_id=project_id, revision_id=revision_id, recipient_email=req.recipient_email)
    assert updated is not None
    return updated


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=settings.port, reload=False)
