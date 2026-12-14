"""Evaluation runner for Task 1: benchmarks retrieval modes and optional Claude model comparison."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any

TASK1_DIR = Path(__file__).resolve().parents[1]
if str(TASK1_DIR) not in sys.path:
    sys.path.insert(0, str(TASK1_DIR))

from app.config import settings
from app.db import KnowledgeDB
from app.models import QueryRequest
from app.qa import answer_question
from ingestion.crawler import run_ingestion
from retrieval.search import search_knowledge


async def benchmark_retrieval_modes(db: KnowledgeDB, cases: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [c for c in cases if c["expected_status"] == "answered"]
    summary: dict[str, Any] = {}
    for mode in ("vector", "keyword", "hybrid", "hybrid_rerank"):
        hits_at_3 = 0
        for case in answerable:
            results = await search_knowledge(db, case["question"], top_k=3, mode=mode)  # type: ignore[arg-type]
            if any(case["expected_url_substring"] in r.article_url for r in results):
                hits_at_3 += 1
        recall = round(hits_at_3 / len(answerable), 4) if answerable else 0.0
        summary[mode] = {"hits_at_3": hits_at_3, "total": len(answerable), "recall_at_3": recall}
    return summary


async def evaluate_qa(db: KnowledgeDB, cases: list[dict[str, Any]], model: str, live: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    latencies: list[float] = []
    costs: list[float] = []
    passed_count = 0
    citation_ok_count = 0
    answerable_count = 0
    abstention_ok_count = 0
    abstention_total = 0

    for case in cases:
        req = QueryRequest(
            question=case["question"],
            top_k=5,
            search_mode="hybrid_rerank",
            model=model,
            auto_escalate=False,
        )
        resp = await answer_question(db, req)
        latencies.append(resp.usage.latency_ms)
        costs.append(resp.usage.estimated_cost_usd)

        status_match = resp.status == case["expected_status"]
        keyword_hits = all(kw.lower() in resp.answer.lower() for kw in case.get("expected_keywords", []))
        citation_match = True
        if case["expected_status"] == "answered":
            answerable_count += 1
            citation_match = any(
                case["expected_url_substring"] in s.url for s in resp.sources
            )
            if citation_match:
                citation_ok_count += 1
        else:
            abstention_total += 1
            if status_match and resp.needs_human:
                abstention_ok_count += 1

        passed = status_match and citation_match and (keyword_hits if case["expected_status"] == "answered" else True)
        if passed:
            passed_count += 1

        rows.append(
            {
                "task": "knowledge",
                "case_id": case["case_id"],
                "category": case["category"],
                "model": f"{model} ({resp.usage.mode})",
                "expected": case["expected_status"],
                "actual": resp.status,
                "quality": 1.0 if passed else 0.0,
                "latency_ms": resp.usage.latency_ms,
                "cost_usd": resp.usage.estimated_cost_usd,
                "passed": passed,
                "failure_reason": "" if passed else f"status={resp.status}, citation={citation_match}, kw={keyword_hits}",
            }
        )

    sorted_lat = sorted(latencies)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    metrics = {
        "model": model,
        "execution_mode": "live_claude" if (live and settings.anthropic_api_key) else "offline_extractive",
        "total_cases": len(cases),
        "passed": passed_count,
        "pass_rate": round(passed_count / len(cases), 4) if cases else 0.0,
        "citation_accuracy": round(citation_ok_count / answerable_count, 4) if answerable_count else 0.0,
        "abstention_accuracy": round(abstention_ok_count / abstention_total, 4) if abstention_total else 0.0,
        "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
        "avg_cost_usd": round(sum(costs) / len(costs), 6) if costs else 0.0,
    }
    return rows, metrics


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Run live Claude comparison when ANTHROPIC_API_KEY is set")
    args = parser.parse_args()

    dataset_path = Path(__file__).parent / "dataset.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as tmpdir:
        eval_db = KnowledgeDB(Path(tmpdir) / "eval_kb.db")
        await run_ingestion(eval_db, mode="seed", max_pages=50, resume=False)

        retrieval_bench = await benchmark_retrieval_modes(eval_db, cases)
        all_rows: list[dict[str, Any]] = []
        summaries: list[dict[str, Any]] = []

        if args.live and settings.anthropic_api_key:
            for m in (settings.primary_model, settings.fast_model):
                rows, summary = await evaluate_qa(eval_db, cases, model=m, live=True)
                all_rows.extend(rows)
                summaries.append(summary)
        else:
            rows, summary = await evaluate_qa(eval_db, cases, model="offline_extractive", live=False)
            all_rows.extend(rows)
            summaries.append(summary)

        csv_path = Path(__file__).parent / "results.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)

        report = {
            "retrieval_comparison": retrieval_bench,
            "qa_summaries": summaries,
            "csv_path": str(csv_path),
        }
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
