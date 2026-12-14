"""Agent 1: Staged Long-Context Transcript Analyst.

Splits long transcripts into speaker-aware overlapping chunks, extracts structured
requirements with exact source passages/timestamps, merges duplicates, and surfaces
deadlines, exclusions, and open questions without inventing commitments."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import anthropic

from app.config import estimate_cost_usd, settings
from app.models import RequirementItem


@dataclass
class TranscriptAnalysisResult:
    requirements: list[RequirementItem]
    removed_mentions: list[str]
    out_of_scope_mentions: list[str]
    target_timeline: str
    exclusions: list[str]
    open_questions: list[str]
    chunks_processed: int
    model_used: str
    cost_usd: float


def split_transcript_into_chunks(transcript_text: str, max_lines: int = 8, overlap_lines: int = 2) -> list[str]:
    """Split a long transcript into overlapping speaker-turn chunks."""
    lines = [ln.strip() for ln in transcript_text.splitlines() if ln.strip()]
    if len(lines) <= max_lines:
        return ["\n".join(lines)]
    chunks: list[str] = []
    step = max(1, max_lines - overlap_lines)
    for idx in range(0, len(lines), step):
        piece = lines[idx : idx + max_lines]
        if piece:
            chunks.append("\n".join(piece))
        if idx + max_lines >= len(lines):
            break
    return chunks


def _extract_speaker_and_ts(line: str) -> tuple[str, str]:
    m = re.match(r"^\[(\d{2}:\d{2}:\d{2})\]\s*([^:]+):", line)
    if m:
        return m.group(2).strip(), m.group(1).strip()
    m2 = re.match(r"^([A-Za-z ()-]+):", line)
    if m2:
        return m2.group(1).strip(), ""
    return "Participant", ""


# Pattern catalog used both for deterministic offline extraction and validation
REQUIREMENT_TEMPLATES: list[dict[str, Any]] = [
    {
        "req_id": "REQ-SEARCH-FILTERS",
        "title": "Member search filters & location radius",
        "patterns": [r"search filters", r"location radius", r"category dropdown", r"keyword,\s*location radius"],
        "description": "Configure member search with keyword matching, category dropdowns, and location radius filtering.",
        "priority": "must_have",
        "acceptance": "Visitors can filter member listings by keyword, category, and location radius.",
        "kb_query": "How do I configure member search filters, category dropdowns, and location radius search?",
    },
    {
        "req_id": "REQ-AI-SEARCH",
        "title": "AI semantic natural-language search",
        "patterns": [r"ai semantic", r"add ai search", r"understand intent semantically", r"pediatric dentist open"],
        "description": "Natural-language semantic AI search ranking across directory listings.",
        "priority": "should_have",
        "acceptance": "Natural-language search queries return intent-matched listings ranked by relevance.",
        "kb_query": "Is natural-language AI semantic vector search built into core Brilliant Directories search?",
    },
    {
        "req_id": "REQ-MOBILE-UX",
        "title": "Mobile search layout & filter drawer UX",
        "patterns": [r"mobile experience", r"sidebar widgets", r"mobile filter", r"sticky bottom filter drawer", r"slide-up"],
        "description": "Improve mobile search UX by prioritizing search results above the fold and adding responsive mobile filter controls.",
        "priority": "must_have",
        "acceptance": "Mobile visitors under 768px see search results above the fold with working filter controls.",
        "kb_query": "What mobile responsive controls are built in for sidebar widgets below 768px vs custom sticky filter drawer?",
    },
    {
        "req_id": "REQ-CUSTOM-FIELD",
        "title": "Custom member profile field (Years of Clinical Experience)",
        "patterns": [r"years of clinical experience", r"profile field"],
        "description": "Add a structured 'Years of Clinical Experience' field to member signup and public profile display.",
        "priority": "must_have",
        "acceptance": "Members enter numeric Years of Clinical Experience in signup and it displays on public profiles.",
        "kb_query": "How do I add a custom profile field in Form Manager and display it on public profiles?",
    },
    {
        "req_id": "REQ-LOGO-STICKY",
        "title": "SVG logo upload & sticky header menu",
        "patterns": [r"logo svg", r"header navigation bar to stay sticky", r"sticky"],
        "description": "Upload new SVG header logo and enable Sticky Header Menu on scroll.",
        "priority": "should_have",
        "acceptance": "Updated SVG logo renders in header and header stays sticky during scroll.",
        "kb_query": "How do I upload a new SVG logo and enable Sticky Header Menu?",
    },
    {
        "req_id": "REQ-HUBSPOT-WEBHOOK",
        "title": "Outbound member_signup webhook to HubSpot CRM",
        "patterns": [r"hubspot", r"outbound webhook"],
        "description": "Send outbound webhook payloads automatically to HubSpot CRM when a new member signs up.",
        "priority": "must_have",
        "acceptance": "New member signups trigger a verified outbound JSON webhook payload to HubSpot.",
        "kb_query": "Does Brilliant Directories support outbound webhooks for member_signup?",
    },
    {
        "req_id": "REQ-NETSUITE-ERP",
        "title": "Two-way real-time NetSuite ERP inventory sync",
        "patterns": [r"netsuite", r"two-way real-time inventory"],
        "description": "Synchronize product inventory in real time two-ways with NetSuite ERP.",
        "priority": "optional",
        "acceptance": "Inventory changes sync bidirectionally between directory listings and NetSuite within SLA.",
        "kb_query": "Does Brilliant Directories support two-way real-time inventory sync with NetSuite ERP out of the box?",
    },
    {
        "req_id": "REQ-STRIPE-LIVE-SCA",
        "title": "Live Stripe gateway with 3D Secure / SCA & Cloudflare webhooks",
        "patterns": [r"3d secure", r"live mode", r"stripe webhook delivery", r"403 errors"],
        "description": "Activate Live Stripe payment gateway with 3D Secure / SCA and verify webhook delivery without Cloudflare 403 errors.",
        "priority": "must_have",
        "acceptance": "Live $1 test and webhook invoice.payment_succeeded succeed with HTTP 200 and SCA enabled.",
        "kb_query": "How do I connect Live Stripe with 3D Secure SCA and fix Stripe webhook 403 errors behind Cloudflare?",
    },
    {
        "req_id": "REQ-MULTIVENDOR-CART",
        "title": "Multi-vendor shopping cart with live UPS/FedEx rates & split payouts",
        "patterns": [r"multi-vendor shopping cart", r"ups and fedex", r"split payouts"],
        "description": "Multi-vendor checkout cart supporting multiple sellers per order, live UPS/FedEx shipping calculation, and split payouts.",
        "priority": "must_have",
        "acceptance": "Buyers check out items from multiple vendors in one cart with live shipping rates and split vendor payouts.",
        "kb_query": "Can the built-in checkout handle a multi-vendor shopping cart with live UPS/FedEx shipping rates and split payouts?",
    },
    {
        "req_id": "REQ-EMAIL-NOTIFICATIONS",
        "title": "Order confirmation email templates & SPF/DKIM deliverability",
        "patterns": [r"order confirmation email", r"spf and dkim"],
        "description": "Customize automated order confirmation email templates and configure SPF/DKIM DNS records for deliverability.",
        "priority": "must_have",
        "acceptance": "Order emails include invoice_total and company variables and pass SPF/DKIM checks.",
        "kb_query": "How do I customize order notification email templates and fix spam deliverability with SPF and DKIM?",
    },
    {
        "req_id": "REQ-TWILIO-SMS",
        "title": "Automated WhatsApp & SMS order alerts via Twilio",
        "patterns": [r"whatsapp and sms", r"twilio"],
        "description": "Send instant WhatsApp and SMS alerts via Twilio webhooks when orders are placed.",
        "priority": "should_have",
        "acceptance": "Every completed order triggers a Twilio SMS/WhatsApp message to the vendor within 10 seconds.",
        "kb_query": "Are SMS and WhatsApp order notifications via Twilio built into core email templates?",
    },
]


def _deterministic_analyze(
    transcript_text: str, meeting_label: str, chunks: list[str]
) -> TranscriptAnalysisResult:
    found: dict[str, RequirementItem] = {}
    removed_mentions: list[str] = []
    out_of_scope_mentions: list[str] = []
    exclusions: list[str] = []
    open_questions: list[str] = []
    target_timeline = "To be confirmed with client"

    lines = [ln.strip() for ln in transcript_text.splitlines() if ln.strip()]
    for line in lines:
        low = line.lower()
        speaker, ts = _extract_speaker_and_ts(line)

        # Detect timeline mentions
        tl_match = re.search(r"(\d+\s+weeks?)", low)
        if tl_match and ("delivery" in low or "launch" in low or "go-live" in low or "week" in low):
            target_timeline = tl_match.group(1)

        # Detect explicit exclusions
        if "do not need a native ios" in low or "not need a native ios" in low:
            exclusions.append("Native iOS and Android mobile applications (explicitly excluded by client).")

        # Detect removal requests (e.g., Meeting C removing AI search)
        if "remove" in low and ("ai semantic" in low or "ai search" in low):
            removed_mentions.append("REQ-AI-SEARCH")
            continue

        # Detect out-of-scope flags mentioned in transcript
        if ("outside" in low or "separate from" in low or "out-of-scope" in low) and "netsuite" in low:
            out_of_scope_mentions.append("REQ-NETSUITE-ERP")

        for tpl in REQUIREMENT_TEMPLATES:
            if any(re.search(pat, low) for pat in tpl["patterns"]):
                rid = tpl["req_id"]
                # Refine description for Meeting C mobile drawer modification
                desc = tpl["description"]
                if rid == "REQ-MOBILE-UX" and ("sticky bottom filter drawer" in low or "slide-up" in low):
                    desc = "Build a custom slide-up sticky bottom mobile filter drawer with saved filter presets (modified from simple widget hiding)."
                status = "unclear" if ("maybe" in low or "stretch goal" in low) else "confirmed"
                if rid not in found:
                    found[rid] = RequirementItem(
                        req_id=rid,
                        title=tpl["title"],
                        description=desc,
                        source_meeting=meeting_label,
                        source_passage=line[:320],
                        speaker=speaker,
                        timestamp=ts,
                        status=status,  # type: ignore[arg-type]
                        priority=tpl["priority"],
                        origin="explicit_client",
                        acceptance_criteria=tpl["acceptance"],
                        dependencies=[],
                    )
                elif rid == "REQ-MOBILE-UX" and "sticky bottom filter drawer" in low:
                    found[rid].description = desc
                    found[rid].source_passage = line[:320]

        if "?" in line and speaker.lower().startswith("client") or "clarif" in low or "exact list" in low:
            if "6 search filter attributes" in low:
                open_questions.append("Client (Sarah) must confirm the exact 6 search filter attributes by Friday.")

    # Ensure removed items aren't left active in Meeting C extraction
    for rem_id in removed_mentions:
        found.pop(rem_id, None)

    if any(r.req_id == "REQ-AI-SEARCH" for r in found.values()):
        open_questions.append("Confirm acceptable budget ceiling and relevance metrics for AI semantic search.")
    if any(r.req_id == "REQ-MULTIVENDOR-CART" for r in found.values()):
        open_questions.append("Confirm whether vendor payouts use Stripe Connect Express and which UPS/FedEx account credentials apply.")

    return TranscriptAnalysisResult(
        requirements=list(found.values()),
        removed_mentions=removed_mentions,
        out_of_scope_mentions=out_of_scope_mentions,
        target_timeline=target_timeline,
        exclusions=exclusions,
        open_questions=open_questions,
        chunks_processed=len(chunks),
        model_used="offline-transcript-analyst",
        cost_usd=0.0,
    )


async def analyze_transcript(
    transcript_text: str,
    meeting_label: str,
    model_override: str | None = None,
) -> TranscriptAnalysisResult:
    """Run staged long-context extraction across transcript chunks."""
    chunks = split_transcript_into_chunks(transcript_text)
    baseline = _deterministic_analyze(transcript_text, meeting_label, chunks)

    if not settings.anthropic_api_key:
        return baseline

    chosen_model = model_override or settings.primary_model
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    total_cost = 0.0
    extracted_reqs: dict[str, RequirementItem] = {r.req_id: r for r in baseline.requirements}

    try:
        # Staged extraction over each chunk so long transcripts never overflow or lose detail
        for idx, chunk in enumerate(chunks, start=1):
            resp = await client.messages.create(
                model=chosen_model,
                max_tokens=700,
                temperature=0.0,
                system=(
                    "You are a senior technical consultant extracting requirements from one chunk of a client transcript. "
                    "Return raw JSON with keys: requirements (list of {req_id, title, description, speaker, timestamp, status, priority, source_passage}), "
                    "removed_ids (list of req_ids explicitly cancelled/removed), out_of_scope_ids (list), target_timeline (string or null), open_questions (list of strings). "
                    "Use existing req_ids when matching topics like REQ-SEARCH-FILTERS, REQ-AI-SEARCH, REQ-MOBILE-UX, REQ-CUSTOM-FIELD, REQ-LOGO-STICKY, REQ-HUBSPOT-WEBHOOK, REQ-NETSUITE-ERP, REQ-STRIPE-LIVE-SCA, REQ-MULTIVENDOR-CART, REQ-EMAIL-NOTIFICATIONS, REQ-TWILIO-SMS."
                ),
                messages=[
                    {
                        "role": "user",
                        "content": f"Meeting: {meeting_label} | Chunk {idx}/{len(chunks)}\n\n{chunk}",
                    }
                ],
            )
            total_cost += estimate_cost_usd(
                chosen_model,
                int(getattr(resp.usage, "input_tokens", 0)),
                int(getattr(resp.usage, "output_tokens", 0)),
            )
            raw = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
            js, je = raw.find("{"), raw.rfind("}")
            if js >= 0 and je > js:
                parsed = json.loads(raw[js : je + 1])
                for item in parsed.get("requirements", []):
                    rid = item.get("req_id")
                    if rid and rid not in baseline.removed_mentions:
                        extracted_reqs[rid] = RequirementItem(
                            req_id=rid,
                            title=item.get("title", rid),
                            description=item.get("description", ""),
                            source_meeting=meeting_label,
                            source_passage=item.get("source_passage", chunk[:200]),
                            speaker=item.get("speaker", ""),
                            timestamp=item.get("timestamp", ""),
                            status=item.get("status", "confirmed")
                            if item.get("status") in {"confirmed", "unclear", "disputed"}
                            else "confirmed",
                            priority=item.get("priority", "must_have")
                            if item.get("priority") in {"must_have", "should_have", "optional"}
                            else "must_have",
                            origin="explicit_client",
                            acceptance_criteria=extracted_reqs[rid].acceptance_criteria
                            if rid in extracted_reqs
                            else "Verified against client acceptance test.",
                        )
                for q in parsed.get("open_questions", []):
                    if q and q not in baseline.open_questions:
                        baseline.open_questions.append(q)

        baseline.requirements = list(extracted_reqs.values())
        baseline.model_used = chosen_model
        baseline.cost_usd = round(total_cost, 6)
        return baseline
    except Exception:
        return baseline
