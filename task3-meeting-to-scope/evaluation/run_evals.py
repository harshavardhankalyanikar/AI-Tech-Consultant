"""Evaluation runner for Task 3 Meeting-to-Scope.

Spawns an isolated Task 1 Knowledge Brain HTTP server on a local evaluation port
so Task 3's Feasibility Agent exercises the real HTTP API contract end-to-end."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

TASK3_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = TASK3_DIR.parent
if str(TASK3_DIR) not in sys.path:
    sys.path.insert(0, str(TASK3_DIR))

from agents.orchestrator import process_meeting_transcript
from app.config import settings
from app.db import ScopeDB
from app.knowledge_client import KnowledgeBrainClient
from app.models import ProcessTranscriptRequest


async def wait_for_kb(url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_sec
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.perf_counter() < deadline:
            try:
                r = await client.get(f"{url}/health")
                if r.status_code == 200 and r.json().get("active_articles", 0) > 0:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.3)
    raise RuntimeError("Timed out waiting for temporary Task 1 Knowledge Brain eval server")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()

    dataset = json.loads((Path(__file__).parent / "dataset.json").read_text(encoding="utf-8"))
    transcripts_dir = TASK3_DIR / "transcripts"
    tr_texts = {p.name: p.read_text(encoding="utf-8") for p in transcripts_dir.glob("*.txt")}

    with tempfile.TemporaryDirectory() as tmp:
        eval_port = 8111
        kb_env = os.environ.copy()
        kb_env["TASK1_PORT"] = str(eval_port)
        kb_env["KB_DB_PATH"] = str(Path(tmp) / "kb_eval.db")
        kb_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(eval_port)],
            cwd=str(ROOT_DIR / "task1-knowledge-brain"),
            env=kb_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            kb_url = f"http://127.0.0.1:{eval_port}"
            await wait_for_kb(kb_url)

            scope_db = ScopeDB(Path(tmp) / "scope.db")
            kb_ok = KnowledgeBrainClient(base_url=kb_url, api_key=settings.kb_api_key, timeout_sec=10.0)
            kb_down = KnowledgeBrainClient(base_url="http://127.0.0.1:59998", api_key="", timeout_sec=0.5)

            use_live = args.live and bool(settings.anthropic_api_key)
            models = [settings.primary_model, settings.fast_model] if use_live else ["offline-multi-agent"]

            rows: list[dict[str, Any]] = []
            summaries: list[dict[str, Any]] = []

            for m in models:
                model_arg = m if use_live else None
                rev_a = await process_meeting_transcript(
                    scope_db,
                    kb_ok,
                    ProcessTranscriptRequest(
                        project_id="eval-proj-a",
                        project_name="BrightSmile Eval",
                        meeting_label="Meeting A",
                        transcript_text=tr_texts["meeting_a_website.txt"],
                        model=model_arg,
                    ),
                )
                scope_db.approve_revision("eval-proj-a", rev_a["revision_id"], "Lead Consultant", "Approved baseline")

                rev_c = await process_meeting_transcript(
                    scope_db,
                    kb_ok,
                    ProcessTranscriptRequest(
                        project_id="eval-proj-a",
                        project_name="BrightSmile Eval",
                        meeting_label="Meeting C",
                        transcript_text=tr_texts["meeting_c_followup.txt"],
                        model=model_arg,
                    ),
                )
                rev_b = await process_meeting_transcript(
                    scope_db,
                    kb_ok,
                    ProcessTranscriptRequest(
                        project_id="eval-proj-b",
                        project_name="CraftSupply Eval",
                        meeting_label="Meeting B",
                        transcript_text=tr_texts["meeting_b_ecommerce.txt"],
                        model=model_arg,
                    ),
                )
                rev_down = await process_meeting_transcript(
                    scope_db,
                    kb_down,
                    ProcessTranscriptRequest(
                        project_id="eval-proj-down",
                        project_name="KB Down Eval",
                        meeting_label="Meeting A",
                        transcript_text=tr_texts["meeting_a_website.txt"],
                        model=model_arg,
                    ),
                )

                revs = {
                    "meeting_a_website.txt": rev_a,
                    "meeting_b_ecommerce.txt": rev_b,
                    "meeting_c_followup.txt": rev_c,
                }

                passed_count = 0
                for tc in dataset:
                    rev = rev_down if tc["kind"] == "kb_unavailable_safety" else revs[tc["transcript"]]
                    ok = False
                    kind = tc["kind"]
                    if kind == "extraction":
                        feas_map = {f["req_id"]: f["classification"] for f in rev["feasibility"]}
                        ok = feas_map.get(tc["expected_req_id"]) == tc["expected_feasibility"]
                    elif kind == "exclusion":
                        ok = tc["expected_keyword"].lower() in " ".join(rev["scope"]["explicit_exclusions"]).lower()
                    elif kind == "open_question":
                        ok = tc["expected_keyword"].lower() in " ".join(rev["scope"]["open_questions_and_risks"]).lower()
                    elif kind == "timeline":
                        ok = tc["expected_keyword"].lower() in " ".join(rev["scope"]["assumptions_and_dependencies"]).lower()
                    elif kind.startswith("diff_"):
                        diff_items = (rev.get("diff_report") or {}).get("items", [])
                        if kind == "diff_deadline":
                            ok = tc["expected_keyword"].lower() in ((rev.get("diff_report") or {}).get("deadline_change") or "").lower()
                        else:
                            target_type = kind.replace("diff_", "")
                            ok = any(d["req_id"] == tc["expected_req_id"] and d["change_type"] == target_type for d in diff_items)
                    elif kind == "approval_gate":
                        ok = rev["approval_status"] == tc["expected_status"]
                    elif kind == "estimate_range":
                        tasks = [t for t in rev["estimation"]["tasks"] if t["req_id"] == tc["expected_req_id"]]
                        ok = bool(tasks) and all(t["low_hours"] <= t["likely_hours"] <= t["high_hours"] for t in tasks)
                    elif kind == "staged_chunking":
                        ok = rev["telemetry"]["chunks_processed"] >= tc["min_chunks"]
                    elif kind == "kb_unavailable_safety":
                        ok = all(f["classification"] == "needs_clarification" for f in rev["feasibility"])
                    elif kind == "proposal_consistency":
                        ok = tc["expected_keyword"].lower() in " ".join(rev["scope"]["explicit_exclusions"]).lower()

                    if ok:
                        passed_count += 1
                    rows.append(
                        {
                            "task": "scope",
                            "case_id": tc["case_id"],
                            "kind": kind,
                            "model": m,
                            "passed": ok,
                            "latency_ms": rev["telemetry"].get("latency_ms", 0),
                            "cost_usd": rev["telemetry"].get("total_cost_usd", 0),
                        }
                    )

                summaries.append(
                    {
                        "model": m,
                        "execution_mode": "live_claude" if use_live else "offline_multi_agent",
                        "total_cases": len(dataset),
                        "passed": passed_count,
                        "pass_rate": round(passed_count / len(dataset), 4),
                        "avg_latency_ms": round(sum(r["telemetry"]["latency_ms"] for r in (rev_a, rev_b, rev_c)) / 3, 2),
                    }
                )

            csv_path = Path(__file__).parent / "results.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            print(json.dumps({"summaries": summaries, "csv_path": str(csv_path)}, indent=2))
        finally:
            kb_proc.terminate()
            kb_proc.wait(timeout=5)


if __name__ == "__main__":
    asyncio.run(main())
