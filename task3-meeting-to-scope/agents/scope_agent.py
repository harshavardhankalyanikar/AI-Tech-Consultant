"""Agent 3: Scope Agent.

Converts requirements + Knowledge Brain feasibility findings into a structured Scope of Work
with testable acceptance criteria, exclusions, dependencies, and open questions."""

from __future__ import annotations

from agents.transcript_analyst import TranscriptAnalysisResult
from app.models import DeliverableItem, FeasibilityAssessment, ScopeOfWork


def build_scope_of_work(
    project_name: str,
    analysis: TranscriptAnalysisResult,
    feasibility: list[FeasibilityAssessment],
    out_of_scope_ids: set[str] | None = None,
) -> ScopeOfWork:
    feas_map = {f.req_id: f for f in feasibility}
    oos_set = set(out_of_scope_ids or set()) | set(analysis.out_of_scope_mentions)

    deliverables: list[DeliverableItem] = []
    agreed_requirements: list[str] = []
    exclusions = list(analysis.exclusions)
    open_questions = list(analysis.open_questions)
    assumptions = [
        f"Target timeline requested by client: {analysis.target_timeline}.",
        "All built-in settings changes will be validated in staging prior to production cache clear.",
    ]

    for idx, req in enumerate(analysis.requirements, start=1):
        f = feas_map.get(req.req_id)
        cls = f.classification if f else "needs_clarification"
        is_oos = req.req_id in oos_set

        if is_oos:
            exclusions.append(
                f"{req.title} ({req.req_id}) — flagged as OUT OF SCOPE for separate quotation."
            )
            deliverables.append(
                DeliverableItem(
                    deliverable_id=f"DEL-{idx:03d}",
                    req_id=req.req_id,
                    name=f"[OUT OF SCOPE] {req.title}",
                    approach="Excluded from base sprint; requires separate change-order quotation.",
                    acceptance_criteria="Not included in current baseline delivery.",
                    out_of_scope_flag=True,
                )
            )
            continue

        agreed_requirements.append(
            f"{req.req_id}: {req.description} (Source: {req.source_meeting} {req.timestamp or ''})".strip()
        )
        if cls == "existing_configuration":
            approach = "Configure using built-in Brilliant Directories settings (no custom code required)."
        elif cls == "existing_feature_with_limitation":
            approach = f"Configure built-in capability and extend documented gap: {f.rationale if f else ''}"
        elif cls == "potential_custom_development":
            approach = "Custom engineering / external integration middleware required beyond core settings."
        else:
            approach = "Pending technical clarification and Knowledge Brain human expert verification."
            open_questions.append(
                f"Feasibility unverified for {req.req_id} ({req.title}); requires specialist confirmation before committing."
            )

        deliverables.append(
            DeliverableItem(
                deliverable_id=f"DEL-{idx:03d}",
                req_id=req.req_id,
                name=req.title,
                approach=approach,
                acceptance_criteria=req.acceptance_criteria or f"Verified working behavior for {req.title}.",
                out_of_scope_flag=False,
            )
        )

    if not exclusions:
        exclusions.append("Any third-party SaaS licensing fees (e.g., Twilio, HubSpot, Stripe) are paid directly by client.")

    client_responsibilities = [
        "Provide timely admin/DNS/API credentials and brand assets (e.g., SVG logo, filter attributes).",
        "Complete User Acceptance Testing (UAT) sign-off within 3 business days of staging handoff.",
    ]

    return ScopeOfWork(
        project_objective=f"Deliver verified platform configuration and scoped enhancements for {project_name}.",
        current_problem="Client requests span built-in settings gaps, UX friction, and external integrations requiring clear separation of config vs. custom work.",
        agreed_requirements=agreed_requirements,
        proposed_solution=(
            "Maximize native Brilliant Directories settings first to minimize cost and timeline, "
            "isolating custom engineering only to documented platform limitations."
        ),
        deliverables=deliverables,
        explicit_exclusions=exclusions,
        assumptions_and_dependencies=assumptions,
        client_responsibilities=client_responsibilities,
        open_questions_and_risks=open_questions or ["No unresolved blockers identified; confirm final UAT criteria."],
    )
