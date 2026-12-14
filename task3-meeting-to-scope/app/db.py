"""SQLite persistence for Task 3 projects, approved baselines, revisions, and approval audit trail."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ScopeDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    project_name TEXT NOT NULL,
                    approved_baseline_revision_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transcripts (
                    transcript_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    meeting_label TEXT NOT NULL,
                    meeting_date TEXT NOT NULL,
                    transcript_text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS scope_revisions (
                    revision_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    meeting_label TEXT NOT NULL,
                    requirements_json TEXT NOT NULL,
                    feasibility_json TEXT NOT NULL,
                    scope_json TEXT NOT NULL,
                    estimation_json TEXT NOT NULL,
                    proposal_json TEXT NOT NULL,
                    diff_report_json TEXT,
                    approval_status TEXT NOT NULL DEFAULT 'pending_human_approval',
                    approved_by TEXT,
                    approved_at TEXT,
                    approval_notes TEXT DEFAULT '',
                    sent_to TEXT,
                    sent_at TEXT,
                    telemetry_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );
                """
            )

    def create_or_get_project(self, project_id: str | None, project_name: str) -> str:
        now = utc_now()
        with self.connect() as conn:
            if project_id:
                row = conn.execute(
                    "SELECT project_id FROM projects WHERE project_id = ?", (project_id,)
                ).fetchone()
                if row:
                    return row["project_id"]
            pid = project_id or f"proj-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO projects (project_id, project_name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (pid, project_name, now, now),
            )
            return pid

    def save_transcript(
        self,
        project_id: str,
        meeting_label: str,
        meeting_date: str,
        transcript_text: str,
    ) -> str:
        tid = f"tr-{uuid.uuid4().hex[:8]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO transcripts (transcript_id, project_id, meeting_label, meeting_date, transcript_text, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tid, project_id, meeting_label, meeting_date, transcript_text, utc_now()),
            )
        return tid

    def save_revision(
        self,
        project_id: str,
        meeting_label: str,
        requirements: list[dict[str, Any]],
        feasibility: list[dict[str, Any]],
        scope: dict[str, Any],
        estimation: dict[str, Any],
        proposal: dict[str, Any],
        diff_report: dict[str, Any] | None,
        telemetry: dict[str, Any],
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM scope_revisions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            next_v = int(row["max_v"]) + 1
            rev_id = f"rev-{uuid.uuid4().hex[:8]}"
            now = utc_now()
            conn.execute(
                """
                INSERT INTO scope_revisions (
                    revision_id, project_id, version_number, meeting_label,
                    requirements_json, feasibility_json, scope_json, estimation_json,
                    proposal_json, diff_report_json, approval_status, telemetry_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_human_approval', ?, ?)
                """,
                (
                    rev_id,
                    project_id,
                    next_v,
                    meeting_label,
                    json.dumps(requirements),
                    json.dumps(feasibility),
                    json.dumps(scope),
                    json.dumps(estimation),
                    json.dumps(proposal),
                    json.dumps(diff_report) if diff_report else None,
                    json.dumps(telemetry),
                    now,
                ),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE project_id = ?", (now, project_id))
        return self.get_revision(rev_id)  # type: ignore[return-value]

    def get_approved_baseline(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            proj = conn.execute(
                "SELECT approved_baseline_revision_id FROM projects WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if not proj or not proj["approved_baseline_revision_id"]:
                return None
            return self.get_revision(proj["approved_baseline_revision_id"])

    def get_latest_revision(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM scope_revisions WHERE project_id = ? ORDER BY version_number DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            return self._row_to_revision(row) if row else None

    def get_revision(self, revision_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM scope_revisions WHERE revision_id = ?", (revision_id,)
            ).fetchone()
            return self._row_to_revision(row) if row else None

    def approve_revision(
        self, project_id: str, revision_id: str, reviewer_name: str, notes: str
    ) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            rev = conn.execute(
                "SELECT * FROM scope_revisions WHERE revision_id = ? AND project_id = ?",
                (revision_id, project_id),
            ).fetchone()
            if not rev:
                return None
            conn.execute(
                """
                UPDATE scope_revisions SET
                    approval_status = 'approved',
                    approved_by = ?,
                    approved_at = ?,
                    approval_notes = ?
                WHERE revision_id = ?
                """,
                (reviewer_name, now, notes, revision_id),
            )
            conn.execute(
                """
                UPDATE projects SET
                    approved_baseline_revision_id = ?,
                    updated_at = ?
                WHERE project_id = ?
                """,
                (revision_id, now, project_id),
            )
        return self.get_revision(revision_id)

    def mark_revision_sent(self, project_id: str, revision_id: str, recipient_email: str) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE scope_revisions SET sent_to = ?, sent_at = ?
                WHERE revision_id = ? AND project_id = ?
                """,
                (recipient_email, now, revision_id, project_id),
            )
        return self.get_revision(revision_id)

    def list_projects(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            prows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
            result: list[dict[str, Any]] = []
            for p in prows:
                revs = conn.execute(
                    "SELECT * FROM scope_revisions WHERE project_id = ? ORDER BY version_number DESC",
                    (p["project_id"],),
                ).fetchall()
                trs = conn.execute(
                    "SELECT transcript_id, meeting_label, meeting_date, created_at FROM transcripts WHERE project_id = ? ORDER BY created_at",
                    (p["project_id"],),
                ).fetchall()
                result.append(
                    {
                        "project_id": p["project_id"],
                        "project_name": p["project_name"],
                        "approved_baseline_revision_id": p["approved_baseline_revision_id"],
                        "created_at": p["created_at"],
                        "updated_at": p["updated_at"],
                        "transcripts": [dict(t) for t in trs],
                        "revisions": [self._row_to_revision(r) for r in revs],
                    }
                )
            return result

    @staticmethod
    def _row_to_revision(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "revision_id": row["revision_id"],
            "project_id": row["project_id"],
            "version_number": row["version_number"],
            "meeting_label": row["meeting_label"],
            "requirements": json.loads(row["requirements_json"]),
            "feasibility": json.loads(row["feasibility_json"]),
            "scope": json.loads(row["scope_json"]),
            "estimation": json.loads(row["estimation_json"]),
            "proposal": json.loads(row["proposal_json"]),
            "diff_report": json.loads(row["diff_report_json"]) if row["diff_report_json"] else None,
            "approval_status": row["approval_status"],
            "approved_by": row["approved_by"],
            "approved_at": row["approved_at"],
            "approval_notes": row["approval_notes"],
            "sent_to": row["sent_to"],
            "sent_at": row["sent_at"],
            "telemetry": json.loads(row["telemetry_json"] or "{}"),
            "created_at": row["created_at"],
        }
