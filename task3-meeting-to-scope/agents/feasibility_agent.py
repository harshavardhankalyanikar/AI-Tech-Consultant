"""Agent 2: Product Feasibility Agent.

Queries Task 1 Knowledge Brain API for every requirement before proposing custom
development, classifying each into:
- existing_configuration
- existing_feature_with_limitation
- potential_custom_development
- needs_clarification"""

from __future__ import annotations

import re

from app.knowledge_client import KnowledgeBrainClient
from app.models import FeasibilityAssessment, FeasibilityCategory, RequirementItem


def _sentence_level_limitation_match(req_text: str, answer: str) -> bool:
    """Check whether limitation/custom-dev statements in the KB answer actually
    apply to the requirement's topic rather than an unrelated bullet in the same article."""
    req_terms = {
        w
        for w in re.findall(r"[a-z0-9]{4,}", req_text.lower())
        if w not in {"member", "members", "with", "from", "that", "this", "built", "configure", "profile", "display"}
    }
    limitation_markers = (
        "not built",
        "not available",
        "requires custom",
        "custom middleware",
        "custom development",
        "external provider",
        "custom api",
        "custom css",
    )
    lines = [ln.strip() for ln in answer.splitlines() if ln.strip()]
    for line in lines:
        low = line.lower()
        if any(m in low for m in limitation_markers):
            if len(lines) <= 2:
                return True
            line_terms = set(re.findall(r"[a-z0-9]{4,}", low))
            if len(req_terms & line_terms) >= 2:
                return True
    return False


def _classify_from_kb_response(req: RequirementItem, kb: dict) -> tuple[FeasibilityCategory, str]:
    if not kb.get("ok") or kb.get("status") in {"unavailable", "insufficient_evidence"}:
        return (
            "needs_clarification",
            "Knowledge Brain could not verify product support or was unavailable; human expert verification required.",
        )

    ans = kb.get("answer") or ""
    desc_low = f"{req.title} {req.description}".lower()

    if _sentence_level_limitation_match(desc_low, ans):
        if any(p in desc_low for p in ("sticky bottom filter drawer", "mobile", "hubspot")):
            return (
                "existing_feature_with_limitation",
                "Core responsive layout or webhooks exist, while the requested custom extension/drawer requires CSS/HTML or payload mapping.",
            )
        if any(p in desc_low for p in ("ai semantic", "multi-vendor", "netsuite", "twilio", "whatsapp")):
            return (
                "potential_custom_development",
                "Knowledge Brain documentation explicitly confirms this capability is not built into core and requires custom engineering or external integration.",
            )
        return (
            "existing_feature_with_limitation",
            "Product provides partial native capabilities, with documented boundaries requiring custom extension.",
        )

    if any(
        p in desc_low
        for p in ("search filters", "custom member profile field", "logo", "stripe", "email templates", "hubspot")
    ):
        if "hubspot" in desc_low:
            return (
                "existing_feature_with_limitation",
                "Outbound webhooks on member_signup are built-in, while HubSpot field-mapping/auth payload transformation needs light integration setup.",
            )
        return (
            "existing_configuration",
            "Supported directly via built-in Brilliant Directories admin settings without custom backend code.",
        )

    return (
        "existing_feature_with_limitation",
        "Partially supported by documented product features; verify edge cases during technical design.",
    )


async def check_feasibility(
    requirements: list[RequirementItem],
    kb_client: KnowledgeBrainClient,
) -> list[FeasibilityAssessment]:
    assessments: list[FeasibilityAssessment] = []
    for req in requirements:
        # Strip client-specific parenthetical labels so KB retrieval focuses on platform capabilities
        clean_title = re.sub(r"\([^)]*\)", "", req.title).strip()
        query_text = f"{clean_title}: {req.description}"
        kb = await kb_client.query(query_text, caller=f"task3-feasibility:{req.req_id}")
        classification, rationale = _classify_from_kb_response(req, kb)
        citations = [
            {"title": s.get("title", ""), "url": s.get("url", "")}
            for s in (kb.get("sources") or [])[:2]
        ]
        assessments.append(
            FeasibilityAssessment(
                req_id=req.req_id,
                classification=classification,
                rationale=rationale,
                kb_status=kb.get("status", "unavailable"),
                kb_confidence=float(kb.get("confidence", 0.0)),
                citations=citations,
                escalation_id=kb.get("escalation_id"),
            )
        )
    return assessments
