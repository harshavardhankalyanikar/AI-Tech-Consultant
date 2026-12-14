"""Automated tests for Task 3 Meeting to Scope."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TASK3_DIR = Path(__file__).resolve().parents[1]
if str(TASK3_DIR) not in sys.path:
    sys.path.insert(0, str(TASK3_DIR))

from agents.orchestrator import process_meeting_transcript
from app.db import ScopeDB
from app.models import ProcessTranscriptRequest


class MockKBClient:
    async def query(self, question: str, caller: str = "test") -> dict:
        low = question.lower()
        if "ai semantic" in low or "multi-vendor" in low or "netsuite" in low or "twilio" in low:
            return {
                "ok": True,
                "status": "answered",
                "answer": "This feature is NOT built into the core platform and requires custom development / custom middleware.",
                "sources": [{"title": "Limitations Doc", "url": "https://support.brilliantdirectories.com/limitation"}],
                "confidence": 0.9,
                "needs_human": False,
                "escalation_id": None,
            }
        if "sticky bottom filter drawer" in low or "hubspot" in low:
            return {
                "ok": True,
                "status": "answered",
                "answer": "Core responsive layout or webhooks exist, while custom CSS/HTML or payload mapping is required.",
                "sources": [{"title": "Mobile & Webhooks", "url": "https://support.brilliantdirectories.com/mobile"}],
                "confidence": 0.85,
                "needs_human": False,
                "escalation_id": None,
            }
        return {
            "ok": True,
            "status": "answered",
            "answer": "Supported directly via built-in Admin Settings.",
            "sources": [{"title": "Admin Settings", "url": "https://support.brilliantdirectories.com/settings"}],
            "confidence": 0.92,
            "needs_human": False,
            "escalation_id": None,
        }


@pytest.mark.asyncio
async def test_end_to_end_scope_followup_diff_and_approval_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod

    test_db = ScopeDB(tmp_path / "scope_test.db")
    mock_kb = MockKBClient()
    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod, "kb_client", mock_kb)

    tr_dir = TASK3_DIR / "transcripts"
    meeting_a = (tr_dir / "meeting_a_website.txt").read_text(encoding="utf-8")
    meeting_c = (tr_dir / "meeting_c_followup.txt").read_text(encoding="utf-8")

    # 1. Process Meeting A
    rev_a = await process_meeting_transcript(
        test_db,
        mock_kb,  # type: ignore[arg-type]
        ProcessTranscriptRequest(
            project_id="proj-brightsmile",
            project_name="BrightSmile Directory",
            meeting_label="Meeting A",
            transcript_text=meeting_a,
        ),
    )
    assert rev_a["approval_status"] == "pending_human_approval"
    assert rev_a["telemetry"]["chunks_processed"] >= 2
    feas_map = {f["req_id"]: f["classification"] for f in rev_a["feasibility"]}
    assert feas_map["REQ-SEARCH-FILTERS"] == "existing_configuration"
    assert feas_map["REQ-AI-SEARCH"] == "potential_custom_development"

    # 2. Sending unapproved proposal must return HTTP 403
    with TestClient(main_mod.app) as client:
        denied = client.post(
            f"/projects/proj-brightsmile/revisions/{rev_a['revision_id']}/send",
            json={"recipient_email": "sarah@brightsmile.com"},
        )
        assert denied.status_code == 403

        # 3. Approve Meeting A -> sets approved baseline
        approved = client.post(
            f"/projects/proj-brightsmile/revisions/{rev_a['revision_id']}/approve",
            json={"reviewer_name": "Senior Partner", "notes": "Baseline approved"},
        )
        assert approved.status_code == 200
        assert approved.json()["approval_status"] == "approved"

    # 4. Process Meeting C -> compares against approved baseline
    rev_c = await process_meeting_transcript(
        test_db,
        mock_kb,  # type: ignore[arg-type]
        ProcessTranscriptRequest(
            project_id="proj-brightsmile",
            project_name="BrightSmile Directory",
            meeting_label="Meeting C",
            transcript_text=meeting_c,
        ),
    )
    diff = rev_c["diff_report"]
    assert diff is not None
    assert diff["compared_against_approved_baseline"] is True
    assert diff["baseline_revision_id"] == rev_a["revision_id"]
    changes = {(i["req_id"], i["change_type"]) for i in diff["items"]}
    assert ("REQ-AI-SEARCH", "removed") in changes
    assert ("REQ-MOBILE-UX", "modified") in changes
    assert ("REQ-HUBSPOT-WEBHOOK", "added") in changes
    assert ("REQ-NETSUITE-ERP", "out_of_scope") in changes
    assert "2 weeks" in (diff["deadline_change"] or "")
