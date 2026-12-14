import type { InboxDB } from "../db.js";

export interface PromptVersion {
  version: string;
  instructions: string;
  notes: string;
  isActive: boolean;
  createdAt: string;
}

export const INITIAL_PROMPT_VERSIONS: Array<{ version: string; instructions: string; notes: string; active: boolean }> = [
  {
    version: "v1.0-initial",
    instructions:
      "Write a polite, helpful customer support reply grounded strictly in the Knowledge Brain sources. Cite article titles/URLs. Never promise unverified refunds, custom delivery dates, or pricing.",
    notes: "Baseline drafting prompt.",
    active: true,
  },
  {
    version: "v1.1-concise-policy",
    instructions:
      "Write a concise (under 140 words), structured reply grounded strictly in Knowledge Brain sources: (1) direct answer/steps with exact UI labels, (2) inline source citation, (3) explicit escalation/billing handoff for refunds, quotes, complaints, or custom work. Never invent prices, dates, or buttons.",
    notes: "Refined after reviewer feedback requesting shorter step-by-step replies and explicit policy handoff phrasing.",
    active: false,
  },
];

export function seedPromptVersions(db: InboxDB): void {
  const countRow = db.db.prepare("SELECT COUNT(*) AS cnt FROM prompt_versions").get() as { cnt: number };
  if (countRow.cnt > 0) return;

  const stmt = db.db.prepare(
    "INSERT INTO prompt_versions (version, instructions, notes, is_active, created_at) VALUES (?, ?, ?, ?, ?)"
  );
  const now = new Date().toISOString();
  for (const pv of INITIAL_PROMPT_VERSIONS) {
    stmt.run(pv.version, pv.instructions, pv.notes, pv.active ? 1 : 0, now);
  }
}

export function getActivePromptVersion(db: InboxDB): PromptVersion {
  seedPromptVersions(db);
  const row = db.db
    .prepare("SELECT * FROM prompt_versions WHERE is_active = 1 LIMIT 1")
    .get() as Record<string, unknown> | undefined;
  if (!row) {
    return {
      version: INITIAL_PROMPT_VERSIONS[0]!.version,
      instructions: INITIAL_PROMPT_VERSIONS[0]!.instructions,
      notes: INITIAL_PROMPT_VERSIONS[0]!.notes,
      isActive: true,
      createdAt: new Date().toISOString(),
    };
  }
  return {
    version: String(row.version),
    instructions: String(row.instructions),
    notes: String(row.notes),
    isActive: Boolean(row.is_active),
    createdAt: String(row.created_at),
  };
}

export function listPromptVersions(db: InboxDB): PromptVersion[] {
  seedPromptVersions(db);
  const rows = db.db
    .prepare("SELECT * FROM prompt_versions ORDER BY version")
    .all() as Array<Record<string, unknown>>;
  return rows.map((r) => ({
    version: String(r.version),
    instructions: String(r.instructions),
    notes: String(r.notes),
    isActive: Boolean(r.is_active),
    createdAt: String(r.created_at),
  }));
}

export function activatePromptVersion(db: InboxDB, version: string): PromptVersion {
  seedPromptVersions(db);
  const exists = db.db.prepare("SELECT version FROM prompt_versions WHERE version = ?").get(version);
  if (!exists) {
    throw new Error(`Unknown prompt version: ${version}`);
  }
  db.db.prepare("UPDATE prompt_versions SET is_active = 0").run();
  db.db.prepare("UPDATE prompt_versions SET is_active = 1 WHERE version = ?").run(version);
  db.logAudit("prompt_version_activated", version, {});
  return getActivePromptVersion(db);
}
