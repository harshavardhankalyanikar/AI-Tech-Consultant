# AI Tech Consultant — Capstone Project

One shared **Knowledge Brain** API powering two downstream business workflows (**Inbox Agent** and **Meeting-to-Scope**) behind a unified web console.

| Component | Language | Port | Purpose |
| :--- | :--- | :--- | :--- |
| **Task 1: Knowledge Brain** | Python (FastAPI, SQLite+FTS5) | `8001` | Crawls Brilliant Directories help articles & screenshots, runs hybrid RAG QA with citations, and escalates unknowns. |
| **Task 2: Inbox Agent** | Strict TypeScript (Node.js, Zod, `node:sqlite`) | `8002` | Classifies 52 customer emails, calls Task 1 API for facts, enforces safety locks & 20-streak autonomy, records human edits. |
| **Task 3: Meeting to Scope** | Python (FastAPI, 5-agent pipeline) | `8003` | Splits long transcripts, checks product feasibility via Task 1 API, estimates Low/Likely/High hours, diffs follow-ups against approved baselines. |
| **Unified Web UI** | Strict TypeScript | `3000` | Three founder-friendly tabs connecting all three APIs with visible failure states. |

---

## Prerequisites & Configuration

- **Python 3.12+** (virtual environment `.venv` already configured)
- **Node.js 20+** (tested on Node `v24.20.0`)
- Copy `.env.example` to `.env`:
  ```powershell
  Copy-Item .env.example .env
  ```
- Add your `ANTHROPIC_API_KEY` to `.env` for live Claude models (`claude-sonnet-4-5-20250929` and `claude-haiku-4-5-20251001`) and Claude Vision image analysis.
- Without an API key, all three services run deterministically in **offline grounded mode** using local semantic+FTS5 retrieval, SVG screenshot extraction, and policy guardrails.

---

## One-Command Startup & Docker Deploy

From the repository root:

```powershell
.\.venv\Scripts\python.exe main.py   # or run.py
```

`main.py` builds the UI TypeScript client, starts Task 1 (`8001`), Task 2 (`8002`), Task 3 (`8003`), and the Unified UI (`3000` or `$PORT`), verifies health on every service, and shuts down cleanly on `Ctrl+C` / `SIGTERM`.

**Docker / Cloud Deployment (Render, Railway, Fly.io):**

```powershell
docker compose up --build
# or: docker build -t ai-tech-consultant . && docker run -p 3000:3000 --env-file .env ai-tech-consultant
```

Open **`http://127.0.0.1:3000`** in your browser.

---

## Running Tests & Evaluations

```powershell
# Task 1 unit & API tests
.\.venv\Scripts\python.exe -m pytest task1-knowledge-brain\tests\test_task1.py -v

# Task 2 strict TypeScript check & tests
cmd /c "cd task2-inbox-agent && npm run typecheck && npm test"

# Task 3 multi-agent, baseline diff & approval gate tests
.\.venv\Scripts\python.exe -m pytest task3-meeting-to-scope\tests\test_task3.py -v

# Evaluation suites (add --live after setting ANTHROPIC_API_KEY)
.\.venv\Scripts\python.exe task1-knowledge-brain\evaluation\run_evals.py
.\.venv\Scripts\python.exe task3-meeting-to-scope\evaluation\run_evals.py
cmd /c "cd task2-inbox-agent && npm run eval"   # Requires Task 1 running on :8001
```

---

## Supporting Documents

- [DESIGN.md](file:///c:/Users/ADMIN/Desktop/business_assignment/DESIGN.md) — Problem framing, architectural choices, dropped features, diagram, and failure modes.
- [EVALS.md](file:///c:/Users/ADMIN/Desktop/business_assignment/EVALS.md) — Measured retrieval, accuracy, latency, and safety results across all 3 tasks.
- [AI_LOG.md](file:///c:/Users/ADMIN/Desktop/business_assignment/AI_LOG.md) — Key AI coding prompts and a real bug/design flaw rejected during review.
- [API_CONTRACT.md](file:///c:/Users/ADMIN/Desktop/business_assignment/shared-docs/API_CONTRACT.md) — Standalone Task 1 API reference.
