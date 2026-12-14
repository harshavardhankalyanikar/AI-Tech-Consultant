"""Multi-agent orchestrator for Task 3 Meeting-to-Scope."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path
from typing import Any

from agents.estimation_agent import estimate_scope_effort
from agents.feasibility_agent import check_feasibility
from agents.proposal_agent import generate_client_proposal
from agents.scope_agent import build_scope_of_work
from agents.transcript_analyst import analyze_transcript
from app.db import ScopeDB
from app.knowledge_client import KnowledgeBrainClient
from app.models import ProcessTranscriptRequest

DIFF_ENGINE_PATH = Path(__file__).resolve().parents[1] / "scope-diff" / "diff_engine.py"
_spec = importlib.util.spec_from_file_location("scope_diff_engine", DIFF_ENGINE_PATH)
assert _spec and _spec.loader
_diff_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_diff_mod)
compare_against_approved_baseline = _diff_mod.compare_against_approved_baseline
merge_with_approved_baseline = _diff_mod.merge_with_approved_baseline


async def process_meeting_transcript(
    db: ScopeDB,
    kb_client: KnowledgeBrainClient,
    req: ProcessTranscriptRequest,
) -> dict[str, Any]:
    start = time.perf_counter()
    project_id = db.create_or_get_project(req.project_id, req.project_name)
    db.save_transcript(
        project_id=project_id,
        meeting_label=req.meeting_label,
        meeting_date=req.meeting_date,
        transcript_text=req.transcript_text,
    )

    # 1. Transcript Analyst (staged chunking)
    analysis = await analyze_transcript(
        req.transcript_text,
        meeting_label=req.meeting_label,
        model_override=req.model,
    )

    # Check if project already has an approved baseline for follow-up delta merging
    approved_baseline = db.get_approved_baseline(project_id)
    out_of_scope_ids = set(analysis.out_of_scope_mentions)
    if approved_baseline is not None:
        analysis.requirements = merge_with_approved_baseline(
            baseline_revision=approved_baseline,
            followup_requirements=analysis.requirements,
            explicitly_removed_ids=analysis.removed_mentions,
            out_of_scope_ids=list(out_of_scope_ids),
        )

    # 2. Product Feasibility Agent (calls Task 1 API)
    feasibility = await check_feasibility(analysis.requirements, kb_client)

    # 3. Scope Agent
    scope = build_scope_of_work(
        project_name=req.project_name,
        analysis=analysis,
        feasibility=feasibility,
        out_of_scope_ids=out_of_scope_ids,
    )

    # 4. Estimation Agent
    estimation = estimate_scope_effort(
        scope=scope,
        feasibility=feasibility,
        hourly_rate=req.hourly_rate,
        currency=req.currency,
    )

    # 5. Diff against approved baseline (when a follow-up meeting arrives)
    diff_report = None
    if approved_baseline is not None:
        diff_report = compare_against_approved_baseline(
            baseline_revision=approved_baseline,
            new_requirements=analysis.requirements,
            explicitly_removed_ids=analysis.removed_mentions,
            new_out_of_scope_ids=list(out_of_scope_ids),
            new_timeline=analysis.target_timeline,
            new_likely_hours=estimation.total_likely_hours,
        )

    # 6. Proposal & Review Consistency Agent
    proposal, proposal_cost = await generate_client_proposal(
        project_name=req.project_name,
        meeting_label=req.meeting_label,
        scope=scope,
        estimation=estimation,
        feasibility=feasibility,
        diff_report=diff_report,
        model_override=req.model,
    )

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    telemetry = {
        "chunks_processed": analysis.chunks_processed,
        "model_used": analysis.model_used,
        "total_cost_usd": round(analysis.cost_usd + proposal_cost, 6),
        "latency_ms": latency_ms,
    }

    revision = db.save_revision(
        project_id=project_id,
        meeting_label=req.meeting_label,
        requirements=[r.model_dump() for r in analysis.requirements],
        feasibility=[f.model_dump() for f in feasibility],
        scope=scope.model_dump(),
        estimation=estimation.model_dump(),
        proposal=proposal.model_dump(),
        diff_report=diff_report.model_dump() if diff_report else None,
        telemetry=telemetry,
    )
    return revision
