import type { InboxDB } from "../db.js";
import { activatePromptVersion, getActivePromptVersion } from "../drafting/prompts.js";

export interface FeedbackInsights {
  totalReviews: number;
  editedCount: number;
  editRate: number;
  topCorrectionReasons: Array<{ reason: string; count: number }>;
  activePromptVersion: string;
  recommendation: string;
}

export function analyzeFeedbackForLearning(db: InboxDB): FeedbackInsights {
  const rows = db.db
    .prepare("SELECT was_edited, correction_reason FROM feedback_records")
    .all() as Array<{ was_edited: number; correction_reason: string }>;

  const totalReviews = rows.length;
  const editedCount = rows.filter((r) => r.was_edited === 1).length;
  const editRate = totalReviews > 0 ? Number((editedCount / totalReviews).toFixed(4)) : 0;

  const reasonCounts = new Map<string, number>();
  for (const r of rows) {
    if (r.was_edited === 1 && r.correction_reason.trim()) {
      const key = r.correction_reason.trim().toLowerCase();
      reasonCounts.set(key, (reasonCounts.get(key) ?? 0) + 1);
    }
  }

  const topCorrectionReasons = Array.from(reasonCounts.entries())
    .map(([reason, count]) => ({ reason, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 5);

  const active = getActivePromptVersion(db);
  const recommendation =
    editRate > 0.25 && active.version === "v1.0-initial"
      ? "Edit rate exceeds 25%; promote v1.1-concise-policy to tighten reply length and policy handoffs."
      : "Current prompt version performing within acceptable edit threshold.";

  return {
    totalReviews,
    editedCount,
    editRate,
    topCorrectionReasons,
    activePromptVersion: active.version,
    recommendation,
  };
}

export function promoteOrRollbackPrompt(db: InboxDB, targetVersion: string) {
  return activatePromptVersion(db, targetVersion);
}
