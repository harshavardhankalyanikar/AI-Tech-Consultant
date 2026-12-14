"""Scope comparison engine comparing follow-up meetings strictly against the APPROVED baseline."""

from __future__ import annotations

import re
from typing import Any

from app.models import DiffItem, RequirementItem, ScopeDiffReport


def _extract_weeks(text: str) -> str | None:
    m = re.search(r"(\d+\s+weeks?)", text.lower())
    return m.group(1) if m else None


def merge_with_approved_baseline(
    baseline_revision: dict[str, Any],
    followup_requirements: list[RequirementItem],
    explicitly_removed_ids: list[str],
    out_of_scope_ids: list[str],
) -> list[RequirementItem]:
    """Carry forward unchanged baseline requirements during a follow-up delta meeting,
    applying explicit removals, modifications, additions, and out-of-scope items."""
    removed_set = set(explicitly_removed_ids)
    followup_map = {r.req_id: r for r in followup_requirements}
    merged: list[RequirementItem] = []

    for b_req in baseline_revision.get("requirements", []):
        rid = b_req["req_id"]
        if rid in removed_set:
            continue
        if rid in followup_map:
            merged.append(followup_map[rid])
        else:
            merged.append(RequirementItem(**b_req))

    existing_ids = {r.req_id for r in merged}
    for req in followup_requirements:
        if req.req_id not in existing_ids and req.req_id not in removed_set:
            merged.append(req)
        elif req.req_id in out_of_scope_ids and req.req_id not in existing_ids:
            merged.append(req)

    return merged


def compare_against_approved_baseline(
    baseline_revision: dict[str, Any],
    new_requirements: list[RequirementItem],
    explicitly_removed_ids: list[str],
    new_out_of_scope_ids: list[str],
    new_timeline: str,
    new_likely_hours: float,
) -> ScopeDiffReport:
    base_reqs: dict[str, dict[str, Any]] = {
        r["req_id"]: r for r in baseline_revision.get("requirements", [])
    }
    new_map: dict[str, RequirementItem] = {r.req_id: r for r in new_requirements}
    oos_set = set(new_out_of_scope_ids)
    removed_set = set(explicitly_removed_ids)

    items: list[DiffItem] = []

    # 1. Removed requirements (present in approved baseline, removed in follow-up)
    for rid, b_req in base_reqs.items():
        if rid in removed_set or rid not in new_map:
            items.append(
                DiffItem(
                    req_id=rid,
                    change_type="removed",
                    summary=f"Removed from baseline: '{b_req.get('title', rid)}'.",
                    baseline_text=b_req.get("description", ""),
                    updated_text="",
                    requires_extra_quote=False,
                )
            )

    # 2. Added, modified, and out-of-scope requirements
    for rid, n_req in new_map.items():
        if rid in oos_set:
            items.append(
                DiffItem(
                    req_id=rid,
                    change_type="out_of_scope",
                    summary=f"Out-of-scope request flagged for extra quotation: '{n_req.title}'.",
                    baseline_text="",
                    updated_text=n_req.description,
                    requires_extra_quote=True,
                )
            )
        elif rid not in base_reqs:
            items.append(
                DiffItem(
                    req_id=rid,
                    change_type="added",
                    summary=f"New requirement added: '{n_req.title}'.",
                    baseline_text="",
                    updated_text=n_req.description,
                    requires_extra_quote=True,
                )
            )
        else:
            b_desc = (base_reqs[rid].get("description") or "").strip()
            if b_desc != n_req.description.strip():
                items.append(
                    DiffItem(
                        req_id=rid,
                        change_type="modified",
                        summary=f"Modified requirement '{n_req.title}' compared to approved baseline.",
                        baseline_text=b_desc,
                        updated_text=n_req.description,
                        requires_extra_quote=True,
                    )
                )

    base_assumptions = " ".join(baseline_revision.get("scope", {}).get("assumptions_and_dependencies", []))
    base_timeline = _extract_weeks(base_assumptions)
    deadline_change = None
    if base_timeline and new_timeline and base_timeline != new_timeline.lower():
        deadline_change = f"Target delivery compressed/changed from {base_timeline} to {new_timeline}."

    base_hours = float(baseline_revision.get("estimation", {}).get("total_likely_hours", 0.0))
    hours_delta = round(new_likely_hours - base_hours, 1)

    summary_parts = [
        f"Added: {sum(1 for i in items if i.change_type == 'added')}",
        f"Modified: {sum(1 for i in items if i.change_type == 'modified')}",
        f"Removed: {sum(1 for i in items if i.change_type == 'removed')}",
        f"Out-of-scope: {sum(1 for i in items if i.change_type == 'out_of_scope')}",
    ]
    if deadline_change:
        summary_parts.append(deadline_change)

    return ScopeDiffReport(
        baseline_revision_id=baseline_revision["revision_id"],
        compared_against_approved_baseline=True,
        items=items,
        deadline_change=deadline_change,
        hours_delta_likely=hours_delta,
        summary_text=" | ".join(summary_parts),
    )
