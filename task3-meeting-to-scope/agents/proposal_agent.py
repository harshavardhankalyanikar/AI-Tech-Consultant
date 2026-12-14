"""Agent 5: Proposal and Review Consistency Agent.

Assembles the client-ready proposal from validated scope and estimates, checks
cross-section consistency, and enforces human approval before client delivery."""

from __future__ import annotations

import anthropic

from app.config import estimate_cost_usd, settings
from app.models import (
    ClientProposal,
    EstimationSummary,
    FeasibilityAssessment,
    ScopeDiffReport,
    ScopeOfWork,
)


async def generate_client_proposal(
    project_name: str,
    meeting_label: str,
    scope: ScopeOfWork,
    estimation: EstimationSummary,
    feasibility: list[FeasibilityAssessment],
    diff_report: ScopeDiffReport | None = None,
    model_override: str | None = None,
) -> tuple[ClientProposal, float]:
    warnings: list[str] = []
    unverified = [f.req_id for f in feasibility if f.classification == "needs_clarification"]
    if unverified:
        warnings.append(
            f"Do NOT commit fixed delivery for unverified items: {', '.join(unverified)}."
        )
    oos = [d.name for d in scope.deliverables if d.out_of_scope_flag]
    if oos:
        warnings.append(f"Out-of-scope items excluded from base pricing: {', '.join(oos)}.")

    scope_highlights = [
        f"{d.deliverable_id}: {d.name} — {d.acceptance_criteria}"
        for d in scope.deliverables
        if not d.out_of_scope_flag
    ]
    milestones = [
        "Milestone 1: Built-in configuration & staging validation (Week 1)",
        "Milestone 2: Custom extensions, integration testing & UAT handoff",
        "Milestone 3: Production cutover & cache/monitoring verification",
    ]
    effort_summary = (
        f"Estimated effort ranges from {estimation.total_low_hours}h (Low) to "
        f"{estimation.total_high_hours}h (High), with a Likely estimate of {estimation.total_likely_hours}h "
        f"({estimation.currency} {estimation.estimated_cost_likely:,.2f} at {estimation.currency} {estimation.hourly_rate:.2f}/hr, excluding taxes)."
    )

    exec_summary = (
        f"Prepared from {meeting_label} for {project_name}. "
        f"By verifying requirements against the Knowledge Brain first, {sum(1 for f in feasibility if f.classification == 'existing_configuration')} "
        f"item(s) are solved via native configuration rather than custom engineering. {effort_summary}"
    )

    extra_cost = 0.0
    if settings.anthropic_api_key:
        chosen_model = model_override or settings.primary_model
        try:
            client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
            resp = await client.messages.create(
                model=chosen_model,
                max_tokens=320,
                temperature=0.2,
                system="Write a crisp 3-sentence executive summary for a non-technical business founder based strictly on the provided scope and hour range. Never invent guaranteed prices or unverified features.",
                messages=[{"role": "user", "content": exec_summary}],
            )
            extra_cost = estimate_cost_usd(
                chosen_model,
                int(getattr(resp.usage, "input_tokens", 0)),
                int(getattr(resp.usage, "output_tokens", 0)),
            )
            polished = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
            if polished:
                exec_summary = polished
        except Exception:
            pass

    diff_md = ""
    if diff_report and diff_report.items:
        diff_lines = "\n".join(f"- **{it.change_type.upper()}** ({it.req_id}): {it.summary}" for it in diff_report.items)
        diff_md = f"\n## Scope Changes Since Approved Baseline ({diff_report.baseline_revision_id})\n{diff_lines}\n"
        if diff_report.deadline_change:
            diff_md += f"\n**Timeline Change:** {diff_report.deadline_change}\n"

    markdown_preview = (
        f"# Proposal: {project_name} ({meeting_label})\n\n"
        f"## Executive Summary\n{exec_summary}\n\n"
        f"## Deliverables & Acceptance Criteria\n"
        + "\n".join(f"- {h}" for h in scope_highlights)
        + f"\n\n## Estimated Effort & Pricing Assumptions\n{effort_summary}\n"
        + "\n".join(f"- {p}" for p in estimation.pricing_assumptions)
        + diff_md
        + "\n\n## Exclusions & Open Questions\n"
        + "\n".join(f"- {e}" for e in scope.explicit_exclusions)
        + "\n"
        + "\n".join(f"- Open Question: {q}" for q in scope.open_questions_and_risks)
        + "\n\n_Status: Pending Human Approval — do not send to client until approved._"
    )

    proposal = ClientProposal(
        executive_summary=exec_summary,
        problem_and_solution=scope.proposed_solution,
        scope_highlights=scope_highlights,
        timeline_and_milestones=milestones,
        effort_and_pricing_summary=effort_summary,
        client_responsibilities=scope.client_responsibilities,
        exclusions_and_dependencies=scope.explicit_exclusions + scope.assumptions_and_dependencies,
        risks_and_open_questions=scope.open_questions_and_risks,
        next_steps="Human consultant review and approval required before releasing proposal to client.",
        consistency_warnings=warnings,
        markdown_preview=markdown_preview,
    )
    return proposal, extra_cost
