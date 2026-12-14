# System Design — AI Tech Consultant

## 1. The Business Problem

Small software and consulting agencies face a 90% price compression: websites and customizations that sold for \$2,000 now sell for ~\$200. Coding is no longer the bottleneck—consultant time is burned on three repetitive loops:

1. **Product lookup:** Support staff hunt across hundreds of changing help articles and screenshots for exact setting paths.
2. **Inbox triage:** Staff re-answer common how-to emails, risk inconsistent tone, and must never accidentally promise unauthorized refunds or custom quotes.
3. **Scoping meetings:** Clients speak loosely ("make search better"), developers spend days guessing hours, and follow-up calls silently add scope without repricing.

To scale 10x, one shared source of product truth must power both inbox replies and project scoping—while keeping humans in control of financial, legal, and client commitments.

---

## 2. System Architecture

Task 1 is a standalone Python HTTP service (`:8001`). Tasks 2 (`:8002`, strict TypeScript) and 3 (`:8003`, Python) communicate with Task 1 **exclusively over HTTP (`POST /query`)**, never importing Task 1's retrieval or database code.

```mermaid
flowchart LR
    User["Founder / Support / Consultant"] --> UI["Unified Web UI (:3000, TypeScript)"]

    UI -->|/api/kb| T1["Task 1: Knowledge Brain (:8001, Python)"]
    UI -->|/api/inbox| T2["Task 2: Inbox Agent (:8002, TypeScript)"]
    UI -->|/api/scope| T3["Task 3: Meeting to Scope (:8003, Python)"]

    T2 -->|POST /query| T1
    T3 -->|POST /query| T1

    subgraph KB["Task 1 Internals"]
      Crawl["Polite Resumable Crawler + Daily Diff"] --> Parse["HTML Parser + Claude Vision"]
      Parse --> Store["SQLite + FTS5 + 384d Vectors"]
      Store --> QA["Hybrid RRF + Citation + Abstention"]
      QA -->|Unknown| Esc["Human Escalation -> Versioned KB"]
    end

    subgraph Inbox["Task 2 Internals"]
      Cls["Classifier + Injection Guard"] --> Draft["Tool-Calling Drafter + Zod"]
      Draft --> Rev["Human Review + 20-Streak State Machine"]
    end

    subgraph Scope["Task 3 Internals"]
      A1["1. Staged Transcript Analyst"] --> A2["2. Feasibility Agent"]
      A2 --> A3["3. Scope Agent"]
      A3 --> A4["4. Low/Likely/High Estimator"]
      A4 --> A5["5. Proposal & Approval Gate (403 until approved)"]
      A5 --> Diff["Follow-up Diff vs Approved Baseline"]
    end
```

---

## 3. Design Choices & Rationale

### Task 1 — Knowledge Brain (`task1-knowledge-brain/`)
- **Why SQLite + FTS5 + NumPy vectors instead of an external vector DB?** Zero external Docker/cloud setup, ACID transactions for crawl checkpoints and rollback snapshots (`article_versions`), and native BM25 full-text search alongside 384-dim cosine vectors in one portable `.db` file.
- **Why hybrid RRF search?** Pure vector search misses exact UI tokens like `403` or `SPF`; pure keyword search misses paraphrases. Reciprocal Rank Fusion (`hybrid_rerank`) reached `100%` recall@3 vs `95.45%` vector-only and `90.91%` keyword-only in our benchmark.
- **Why resumable checkpointing & failure isolation?** `ingestion_manifest` persists every URL's `status`, `attempts`, and `content_hash`. An interrupted run (`simulate_interrupt_after`) resumes from the next pending URL without duplicating chunks, and a single failing page never aborts the job.
- **Why multimodal image storage?** Screenshots in Brilliant Directories often carry the exact UI button or toggle name (`"Connect Live Stripe Account"`, `"Sticky Header Menu"`). `image_processor.py` binds each image to its parent article and nearby text, extracts visible UI labels (via Claude Vision when `ANTHROPIC_API_KEY` is set, or SVG DOM inspection offline), and embeds those labels directly into searchable chunks.
- **Why honest abstention & scoped expert resolution?** When retrieval score or domain-term coverage falls below threshold, Task 1 refuses to guess, creates an escalation ticket, and stores expert answers with `universal_fact` and optional `expires_at` flags so one customer's edge case doesn't pollute global answers.

### Task 2 — Inbox Agent (`task2-inbox-agent/`)
- **Why strict TypeScript (`strict: true` + Zod + `node:sqlite`)?** Enforces end-to-end compile-time and runtime schema guarantees across email classification, Knowledge Brain responses, and structured drafts without native C++ build dependencies on Windows.
- **Why safety-lock financial/reputation categories?** The 20-consecutive-approval rule should reduce repetitive how-to/troubleshooting effort, never enable autonomous refunds, quotes, project commitments, or complaint handling. In `src/types.ts` and `src/feedback/store.ts`, `refund_cancellation`, `complaint`, `quote_request`, and `project_request` remain permanently locked for human approval.
- **Why strict draft comparison?** Clicking "Approve" after editing even one line (`normalizeReplyForDiff`) counts as edited and immediately resets `consecutive_unedited` to `0` and disables `autonomyEnabled`.

### Task 3 — Meeting to Scope (`task3-meeting-to-scope/`)
- **Why 5 single-purpose agents instead of 1 giant prompt?** Separating *Transcript Analyst* (staged chunking with timestamps), *Feasibility Agent* (Task 1 API check), *Scope Agent* (acceptance criteria & exclusions), *Estimation Agent* (Low/Likely/High ranges), and *Proposal & Review Agent* makes every handoff inspectable and prevents unverified features from becoming fixed promises.
- **Why check Task 1 before estimating?** Turning a setting on (`existing_configuration`) takes ~2.5h, whereas custom middleware (`potential_custom_development`) takes ~20–40h. Checking Task 1 prevents overquoting clients.
- **Why compare Meeting C against the *approved baseline*?** Comparing against an unapproved AI draft risks silently promoting an unreviewed suggestion into a contract. `ScopeDB` stores `approved_baseline_revision_id`, carries forward unchanged baseline requirements during delta meetings, and returns HTTP `403` on `/send` until a human approves the revision.

---

## 4. Model Choices & Routing

- **Claude at the center:**
  - `claude-sonnet-4-5-20250929` (primary): RAG synthesis in Task 1, tool-calling email drafting in Task 2, and long-transcript analysis / proposal drafting in Task 3.
  - `claude-haiku-4-5-20251001` (fast): Email classification in Task 2 and screenshot label extraction in Task 1.
- **Deterministic offline mode:** When `ANTHROPIC_API_KEY` is unset, all services remain runnable using deterministic extractive synthesis, rule+keyword classification, and regex/turn-based transcript parsing—clearly labeled (`offline_extractive`, `offline-grounded`, `offline-multi-agent`) in telemetry and `EVALS.md`.

---

## 5. Features Intentionally Dropped (and Why)

1. **Real IMAP/SMTP email sending:** Replaced with an auditable SQLite outbox + idempotency keys so testing cannot accidentally email real customers.
2. **Live Whisper audio transcription:** Replaced with timestamped text transcripts so testing is deterministic and reproducible without GPU/audio dependencies.
3. **Multi-tenant auth & Stripe billing UI:** Dropped to focus engineering depth on RAG accuracy, safety guardrails, and scope diffing within the 4-day window.
4. **Full 500-page live crawl on first boot:** Default boot seeds 15 curated Brilliant Directories articles + SVG UI screenshots in <2s so downstream Tasks 2 & 3 work immediately; live sitemap crawling is exposed via `POST /ingestion/run` (`mode: "live"`).

---

## 6. Data Models, Failure Handling & Rollback

### Core Persistence Schemas (SQLite)
- **Task 1 (`knowledge_brain.db`):**
  - `articles` & `article_versions`: canonical URL hash IDs, `version` counter, `active` soft-delete flag, and pre-update snapshots for `POST /ingestion/rollback/{run_id}`.
  - `ingestion_manifest` & `ingestion_runs`: per-URL `status` (`pending`, `completed`, `failed`, `removed`), `attempts`, `last_modified`, and `content_hash` so interrupted runs resume cleanly without duplicate chunks.
  - `chunks` & `chunks_fts` (`FTS5`): heading-aware chunks with attached table headers, `image_ids_json`, and 384-dim `float32` embedding blobs.
  - `images`: parent `article_id`, `section_heading`, `nearby_text`, cached `local_path`, `vision_description`, `vision_mode`, and `uncertain` flag.
  - `escalations`: unanswered questions, snippets, expert resolution, `universal_fact` flag, optional `expires_at`, and `promoted_chunk_id`.
- **Task 2 (`inbox_agent.db`):**
  - `emails`, `feedback_records` (with `idempotency_key` unique index), `category_autonomy` (20-streak state + `safety_locked`), `prompt_versions`, and `audit_log`.
- **Task 3 (`scope_builder.db`):**
  - `projects` (`approved_baseline_revision_id`), `transcripts`, and `scope_revisions` (`requirements_json`, `feasibility_json`, `scope_json`, `estimation_json`, `proposal_json`, `diff_report_json`, `approval_status`, `approved_by`, `sent_to`).

### Failure Modes & Graceful Degradation
1. **Task 1 unavailable:** Task 2 (`KnowledgeBrainClient`) and Task 3 (`KnowledgeBrainClient`) retry transient errors once with strict timeouts. On failure, Task 2 returns `kbStatus: "unavailable"`, sets `requiresHumanApproval: true`, and refuses to fabricate product answers; Task 3 classifies affected requirements as `needs_clarification` and flags warnings in the proposal.
2. **Prompt injection inside help docs or customer emails:** Task 1 strips instruction-like strings inside `<retrieved_evidence>`; Task 2 flags `prompt_injection_blocked`, locks `riskLevel: "critical"`, blocks autonomous sending, and enforces Billing Manager policy.
3. **Corrupted ingestion run:** `POST /ingestion/rollback/{run_id}` restores previous `article_versions` snapshots.
4. **Unapproved scope release:** `POST /projects/{id}/revisions/{rev_id}/send` returns HTTP `403 Forbidden` unless `approval_status == "approved"`.

---

## 7. What Breaks & Next Steps

- **What currently breaks (documented honestly in `EVALS.md`):**
  1. Offline extractive synthesis struggles on multi-column Markdown tables (`KB-016`) compared to LLM synthesis.
  2. Multi-bullet articles containing both built-in settings and limitations in one section can cause conservative over-flagging as `existing_feature_with_limitation` (`SC-001`, `SC-011`).
  3. Deterministic email classification without Claude misclassifies edge-case phrasing like `"how do I ... files"` vs `"issue"` (`EM-006`, `EM-020`).
- **Next steps:**
  1. Run `--live` evaluations with `ANTHROPIC_API_KEY` to benchmark `claude-sonnet-4-5` vs `claude-haiku-4-5` cost/latency/quality side by side.
  2. Execute a scheduled `mode: "live"` crawl of `support.brilliantdirectories.com/support/sitemap.xml` (throttled at `0.5s` delay) and run Claude Vision across real PNG/JPEG help-center screenshots.
  3. Add semantic sentence-level embedding matching for Task 3 requirement deduplication across arbitrary new client domains.
