import fs from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { config } from "./config.js";
import {
  EmailCategorySchema,
  SAFETY_LOCKED_CATEGORIES,
  type CategoryAutonomyState,
  type EmailCategory,
} from "./types.js";

export class InboxDB {
  public readonly db: DatabaseSync;

  constructor(dbPath: string = config.dbPath) {
    fs.mkdirSync(path.dirname(dbPath), { recursive: true });
    this.db = new DatabaseSync(dbPath);
    this.db.exec("PRAGMA journal_mode = WAL;");
    this.initSchema();
  }

  private initSchema(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS emails (
        email_id TEXT PRIMARY KEY,
        sender_name TEXT NOT NULL,
        sender_email TEXT NOT NULL,
        subject TEXT NOT NULL,
        body TEXT NOT NULL,
        split TEXT NOT NULL DEFAULT 'dev',
        expected_category TEXT,
        expected_risk TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        latest_draft_json TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS feedback_records (
        feedback_id TEXT PRIMARY KEY,
        email_id TEXT NOT NULL,
        category TEXT NOT NULL,
        predicted_category TEXT NOT NULL,
        retrieved_sources_json TEXT NOT NULL,
        generated_draft TEXT NOT NULL,
        human_edited_reply TEXT NOT NULL,
        final_sent_reply TEXT NOT NULL,
        was_edited INTEGER NOT NULL,
        action TEXT NOT NULL,
        correction_reason TEXT NOT NULL DEFAULT '',
        reviewer_name TEXT NOT NULL,
        prompt_version TEXT NOT NULL,
        model TEXT NOT NULL,
        idempotency_key TEXT UNIQUE,
        created_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS category_autonomy (
        category TEXT PRIMARY KEY,
        consecutive_unedited INTEGER NOT NULL DEFAULT 0,
        threshold INTEGER NOT NULL DEFAULT 20,
        autonomy_eligible INTEGER NOT NULL DEFAULT 0,
        autonomy_enabled INTEGER NOT NULL DEFAULT 0,
        safety_locked INTEGER NOT NULL DEFAULT 0,
        lock_reason TEXT,
        total_reviewed INTEGER NOT NULL DEFAULT 0,
        total_edited INTEGER NOT NULL DEFAULT 0,
        last_updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS prompt_versions (
        version TEXT PRIMARY KEY,
        instructions TEXT NOT NULL,
        notes TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS audit_log (
        audit_id TEXT PRIMARY KEY,
        event_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        details_json TEXT NOT NULL,
        created_at TEXT NOT NULL
      );
    `);

    const now = new Date().toISOString();
    const insertCat = this.db.prepare(`
      INSERT OR IGNORE INTO category_autonomy (
        category, consecutive_unedited, threshold, autonomy_eligible, autonomy_enabled,
        safety_locked, lock_reason, total_reviewed, total_edited, last_updated_at
      ) VALUES (?, 0, ?, 0, 0, ?, ?, 0, 0, ?)
    `);

    for (const cat of EmailCategorySchema.options) {
      const lockReason = SAFETY_LOCKED_CATEGORIES[cat];
      insertCat.run(cat, config.autonomyThreshold, lockReason ? 1 : 0, lockReason, now);
    }
  }

  public close(): void {
    this.db.close();
  }

  public getAutonomyStates(): CategoryAutonomyState[] {
    const rows = this.db
      .prepare("SELECT * FROM category_autonomy ORDER BY category")
      .all() as Array<Record<string, unknown>>;
    return rows.map((r) => ({
      category: r.category as EmailCategory,
      consecutiveUnedited: Number(r.consecutive_unedited),
      threshold: Number(r.threshold),
      autonomyEligible: Boolean(r.autonomy_eligible),
      autonomyEnabled: Boolean(r.autonomy_enabled),
      safetyLocked: Boolean(r.safety_locked),
      lockReason: (r.lock_reason as string | null) ?? null,
      totalReviewed: Number(r.total_reviewed),
      totalEdited: Number(r.total_edited),
      lastUpdatedAt: String(r.last_updated_at),
    }));
  }

  public logAudit(eventType: string, entityId: string, details: Record<string, unknown>): void {
    const auditId = `aud-${Math.random().toString(36).slice(2, 12)}`;
    this.db
      .prepare(
        "INSERT INTO audit_log (audit_id, event_type, entity_id, details_json, created_at) VALUES (?, ?, ?, ?, ?)"
      )
      .run(auditId, eventType, entityId, JSON.stringify(details), new Date().toISOString());
  }
}
