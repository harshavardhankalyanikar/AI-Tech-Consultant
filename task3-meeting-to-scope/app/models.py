"""Pydantic data contracts for Task 3 Meeting-to-Scope."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


FeasibilityCategory = Literal[
    "existing_configuration",
    "existing_feature_with_limitation",
    "potential_custom_development",
    "needs_clarification",
]


class RequirementItem(BaseModel):
    req_id: str
    title: str
    description: str
    source_meeting: str
    source_passage: str
    speaker: str = ""
    timestamp: str = ""
    status: Literal["confirmed", "unclear", "disputed"] = "confirmed"
    priority: Literal["must_have", "should_have", "optional"] = "must_have"
    origin: Literal["explicit_client", "agent_inferred"] = "explicit_client"
    acceptance_criteria: str = ""
    dependencies: list[str] = Field(default_factory=list)


class FeasibilityAssessment(BaseModel):
    req_id: str
    classification: FeasibilityCategory
    rationale: str
    kb_status: Literal["answered", "insufficient_evidence", "unavailable"]
    kb_confidence: float = 0.0
    citations: list[dict[str, str]] = Field(default_factory=list)
    escalation_id: str | None = None


class DeliverableItem(BaseModel):
    deliverable_id: str
    req_id: str
    name: str
    approach: str
    acceptance_criteria: str
    out_of_scope_flag: bool = False


class ScopeOfWork(BaseModel):
    project_objective: str
    current_problem: str
    agreed_requirements: list[str]
    proposed_solution: str
    deliverables: list[DeliverableItem]
    explicit_exclusions: list[str]
    assumptions_and_dependencies: list[str]
    client_responsibilities: list[str]
    open_questions_and_risks: list[str]


class TaskEstimate(BaseModel):
    task_id: str
    req_id: str
    deliverable_name: str
    phase: str
    description: str
    low_hours: float
    likely_hours: float
    high_hours: float
    reasoning: str
    assumptions: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"


class EstimationSummary(BaseModel):
    tasks: list[TaskEstimate]
    total_low_hours: float
    total_likely_hours: float
    total_high_hours: float
    hourly_rate: float
    currency: str
    estimated_cost_low: float
    estimated_cost_likely: float
    estimated_cost_high: float
    pricing_assumptions: list[str]


class ClientProposal(BaseModel):
    executive_summary: str
    problem_and_solution: str
    scope_highlights: list[str]
    timeline_and_milestones: list[str]
    effort_and_pricing_summary: str
    client_responsibilities: list[str]
    exclusions_and_dependencies: list[str]
    risks_and_open_questions: list[str]
    next_steps: str
    consistency_warnings: list[str] = Field(default_factory=list)
    markdown_preview: str = ""


class DiffItem(BaseModel):
    req_id: str
    change_type: Literal["added", "modified", "removed", "out_of_scope"]
    summary: str
    baseline_text: str = ""
    updated_text: str = ""
    requires_extra_quote: bool = False


class ScopeDiffReport(BaseModel):
    baseline_revision_id: str
    compared_against_approved_baseline: bool
    items: list[DiffItem] = Field(default_factory=list)
    deadline_change: str | None = None
    hours_delta_likely: float = 0.0
    summary_text: str = ""


class ProcessTranscriptRequest(BaseModel):
    project_id: str | None = None
    project_name: str = "Client Website Improvement Project"
    meeting_label: str = "Meeting A"
    meeting_date: str = "2026-10-14"
    transcript_text: str = Field(..., min_length=20)
    hourly_rate: float | None = Field(default=None, gt=0)
    currency: str | None = None
    model: str | None = None


class ApproveRevisionRequest(BaseModel):
    reviewer_name: str = Field(..., min_length=1)
    notes: str = ""


class SendProposalRequest(BaseModel):
    recipient_email: str = Field(..., min_length=3)
