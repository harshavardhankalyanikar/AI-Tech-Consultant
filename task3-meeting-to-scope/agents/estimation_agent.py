"""Agent 4: Estimation Agent.

Breaks each in-scope deliverable into concrete engineering tasks with Low/Likely/High
hours, reasoning, assumptions, and configurable pricing."""

from __future__ import annotations

from app.config import settings
from app.models import (
    EstimationSummary,
    FeasibilityAssessment,
    ScopeOfWork,
    TaskEstimate,
)


def estimate_scope_effort(
    scope: ScopeOfWork,
    feasibility: list[FeasibilityAssessment],
    hourly_rate: float | None = None,
    currency: str | None = None,
) -> EstimationSummary:
    rate = hourly_rate or settings.default_hourly_rate
    curr = currency or settings.default_currency
    feas_map = {f.req_id: f for f in feasibility}

    tasks: list[TaskEstimate] = []
    t_idx = 1

    for d in scope.deliverables:
        if d.out_of_scope_flag:
            continue

        f = feas_map.get(d.req_id)
        cls = f.classification if f else "needs_clarification"

        if cls == "existing_configuration":
            breakdown = [
                ("Configuration & Admin Setup", f"Configure native settings for {d.name}", 1.0, 1.5, 2.5, "Built-in platform setting verified by Knowledge Brain.", "high"),
                ("QA & Cache Verification", f"Test {d.name} across desktop/mobile and clear cache", 0.5, 1.0, 1.5, "Standard regression check.", "high"),
            ]
        elif cls == "existing_feature_with_limitation":
            breakdown = [
                ("Requirements & Technical Design", f"Confirm exact behavior and gap boundaries for {d.name}", 1.5, 2.0, 3.0, "Partial native support; design extension cleanly.", "medium"),
                ("Backend / Webhook / Widget Extension", f"Implement extension for {d.name}", 3.0, 5.0, 8.0, "Custom CSS/HTML widget or webhook payload mapping.", "medium"),
                ("Integration & UAT Testing", f"Verify {d.name} acceptance criteria end-to-end", 1.5, 2.5, 4.0, "Includes edge-case testing and documentation.", "medium"),
            ]
        elif cls == "potential_custom_development":
            is_large = any(k in d.name.lower() for k in ("multi-vendor", "ai semantic", "erp", "netsuite"))
            mult = 1.8 if is_large else 1.0
            breakdown = [
                ("Discovery & Architecture Spike", f"Technical specification and API contract for {d.name}", round(2.0 * mult, 1), round(3.5 * mult, 1), round(6.0 * mult, 1), "Custom engineering requires explicit architectural design.", "low"),
                ("Backend & Integration Engineering", f"Build custom service/middleware for {d.name}", round(6.0 * mult, 1), round(10.0 * mult, 1), round(16.0 * mult, 1), "No built-in platform feature; external APIs & error handling.", "low"),
                ("Frontend UI & State Handling", f"Build user-facing controls for {d.name}", round(3.0 * mult, 1), round(5.0 * mult, 1), round(8.0 * mult, 1), "Responsive UI and loading/error states.", "medium"),
                ("Automated & Acceptance Testing", f"End-to-end tests and deployment docs for {d.name}", round(2.5 * mult, 1), round(4.0 * mult, 1), round(7.0 * mult, 1), "High uncertainty due to external dependencies.", "low"),
            ]
        else:
            breakdown = [
                ("Feasibility Investigation (Spike)", f"Verify undocumented behavior for {d.name}", 2.0, 3.5, 6.0, "Knowledge Brain returned insufficient evidence; effort range intentionally wide.", "low"),
            ]

        for phase, desc, low, likely, high, reason, conf in breakdown:
            tasks.append(
                TaskEstimate(
                    task_id=f"TSK-{t_idx:03d}",
                    req_id=d.req_id,
                    deliverable_name=d.name,
                    phase=phase,
                    description=desc,
                    low_hours=low,
                    likely_hours=likely,
                    high_hours=high,
                    reasoning=reason,
                    assumptions=[
                        "Client provides timely staging access and test credentials.",
                        "Estimates exclude third-party subscription fees.",
                    ],
                    confidence=conf,  # type: ignore[arg-type]
                )
            )
            t_idx += 1

    total_low = round(sum(t.low_hours for t in tasks), 1)
    total_likely = round(sum(t.likely_hours for t in tasks), 1)
    total_high = round(sum(t.high_hours for t in tasks), 1)

    return EstimationSummary(
        tasks=tasks,
        total_low_hours=total_low,
        total_likely_hours=total_likely,
        total_high_hours=total_high,
        hourly_rate=rate,
        currency=curr,
        estimated_cost_low=round(total_low * rate, 2),
        estimated_cost_likely=round(total_likely * rate, 2),
        estimated_cost_high=round(total_high * rate, 2),
        pricing_assumptions=[
            f"Calculated at configurable rate of {curr} {rate:.2f}/hour (excluding taxes/VAT and third-party SaaS licenses).",
            "Low-to-High range reflects technical uncertainty; final fixed quote requires human reviewer approval.",
        ],
    )
