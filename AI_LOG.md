# AI Development Log

**AI Tool Used:** Antigravity Agentic Coding Assistant (full conversation transcript retained per capstone rules).

---

## Five Most Useful Prompts / Directives Used

1. **Cross-Service Boundary Enforcement:**
   *"Design Task 1 (`8001`), Task 2 (`8002`, strict TypeScript), and Task 3 (`8003`, Python) as independent processes where Tasks 2 and 3 consume Task 1 exclusively over `POST /query`, never importing Task 1 internals."*
2. **Resumable Crawler & Screenshot Binding:**
   *"Implement Task 1 ingestion with `ingestion_manifest` checkpointing, `simulate_interrupt_after` resume testing, daily diffing (`added`/`updated`/`removed`), and SVG/Claude-Vision screenshot descriptions embedded directly into section chunks."*
3. **20-Streak Autonomy with Safety Locks:**
   *"Implement Task 2's 20-consecutive-approval rule using normalized text comparison (`normalizeReplyForDiff`) so any 1-character edit resets the streak to 0, while permanently locking financial, quote, complaint, and project categories."*
4. **Baseline-Locked Follow-Up Scope Diff:**
   *"Update Task 3 so follow-up Meeting C merges unchanged requirements from the project's `approved_baseline_revision_id` rather than dropping unmentioned items, and returns HTTP `403` on `/send` until human approval."*
5. **Truthful Evaluation Harness:**
   *"Build deterministic offline + `--live` Claude evaluation harnesses (`25+` cases per task) and report exact measured metrics and real failing cases without fabricating live API scores."*

---

## One Example Where AI-Generated Work Was Rejected and Corrected

- **What happened:** In the first implementation of Task 3's follow-up diff engine (`scope-diff/diff_engine.py`), `compare_against_approved_baseline` compared the raw requirements extracted solely from `meeting_c_followup.txt` against `Meeting A`. Because the client only spoke about *changes* in Meeting C (and did not re-state `REQ-CUSTOM-FIELD` or `REQ-LOGO-STICKY`), the first E2E run falsely reported **`Removed: 3`** instead of **`Removed: 1`** (`REQ-AI-SEARCH`), silently dropping two active baseline deliverables.
- **Correction:** Rejected that naive diff behavior, added `merge_with_approved_baseline()` to carry forward uncancelled baseline deliverables during delta follow-up meetings, and re-verified the E2E run (`Added: 1 | Modified: 1 | Removed: 1 | Out-of-scope: 1`).
