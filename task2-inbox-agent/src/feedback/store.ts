import type { InboxDB } from "../db.js";
import {
  SAFETY_LOCKED_CATEGORIES,
  type CategoryAutonomyState,
  type DraftOutput,
  type EmailCategory,
  type ReviewAction,
} from "../types.js";

/**
 * Exact, documented normalization rule for comparing generated draft vs final sent reply:
 * Converts CRLF -> LF, collapses trailing spaces per line, and trims outer whitespace.
 * Any actual wording change counts as edited and resets the 20-consecutive-approval streak.
 */
export function normalizeReplyForDiff(text: string): string {
  return text
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => line.trimEnd())
    .join("\n")
    .trim();
}

export interface ReviewOutcome {
  feedbackId: string;
  emailId: string;
  category: EmailCategory;
  wasEdited: boolean;
  action: ReviewAction["action"];
  autonomyState: CategoryAutonomyState;
  duplicatePrevented: boolean;
}

export function recordReviewAndUpdateAutonomy(
  db: InboxDB,
  review: ReviewAction,
  draft: DraftOutput
): ReviewOutcome {
  const now = new Date().toISOString();

  // Prevent duplicate sends when an idempotencyKey is retried
  if (review.idempotencyKey) {
    const existing = db.db
      .prepare("SELECT * FROM feedback_records WHERE idempotency_key = ?")
      .get(review.idempotencyKey) as Record<string, unknown> | undefined;
    if (existing) {
      const catState = db
        .getAutonomyStates()
        .find((s) => s.category === (existing.category as EmailCategory))!;
      return {
        feedbackId: String(existing.feedback_id),
        emailId: review.emailId,
        category: existing.category as EmailCategory,
        wasEdited: Boolean(existing.was_edited),
        action: existing.action as ReviewAction["action"],
        autonomyState: catState,
        duplicatePrevented: true,
      };
    }
  }

  const normalizedDraft = normalizeReplyForDiff(draft.suggestedReply);
  const normalizedFinal = normalizeReplyForDiff(review.finalReply);
  const textDiffers = normalizedDraft !== normalizedFinal;

  // An email only counts as unedited if action is "approve" AND final text matches draft
  const wasEdited =
    review.action !== "approve" || textDiffers || draft.policyFlags.includes("unauthorized_financial_or_delivery_commitment");

  const feedbackId = `fb-${Math.random().toString(36).slice(2, 12)}`;
  db.db
    .prepare(
      `INSERT INTO feedback_records (
        feedback_id, email_id, category, predicted_category, retrieved_sources_json,
        generated_draft, human_edited_reply, final_sent_reply, was_edited,
        action, correction_reason, reviewer_name, prompt_version, model,
        idempotency_key, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    )
    .run(
      feedbackId,
      review.emailId,
      draft.category,
      draft.category,
      JSON.stringify(draft.evidence),
      draft.suggestedReply,
      review.finalReply,
      review.finalReply,
      wasEdited ? 1 : 0,
      review.action,
      review.correctionReason,
      review.reviewerName,
      draft.promptVersion,
      draft.model,
      review.idempotencyKey ?? null,
      now
    );

  // Update consecutive counter & safety revocation
  const row = db.db
    .prepare("SELECT * FROM category_autonomy WHERE category = ?")
    .get(draft.category) as Record<string, unknown>;

  const threshold = Number(row.threshold);
  const safetyLocked = Boolean(SAFETY_LOCKED_CATEGORIES[draft.category]);
  const prevConsecutive = Number(row.consecutive_unedited);
  const totalReviewed = Number(row.total_reviewed) + 1;
  const totalEdited = Number(row.total_edited) + (wasEdited ? 1 : 0);

  let nextConsecutive = wasEdited ? 0 : prevConsecutive + 1;
  let autonomyEligible = !safetyLocked && nextConsecutive >= threshold;
  let autonomyEnabled = Boolean(row.autonomy_enabled);

  // Revoke autonomous sending immediately if quality drops (edited/rejected/escalated)
  if (wasEdited || safetyLocked) {
    autonomyEnabled = false;
    if (wasEdited) {
      nextConsecutive = 0;
      autonomyEligible = false;
    }
  }

  db.db
    .prepare(
      `UPDATE category_autonomy SET
        consecutive_unedited = ?,
        autonomy_eligible = ?,
        autonomy_enabled = ?,
        total_reviewed = ?,
        total_edited = ?,
        last_updated_at = ?
      WHERE category = ?`
    )
    .run(
      nextConsecutive,
      autonomyEligible ? 1 : 0,
      autonomyEnabled ? 1 : 0,
      totalReviewed,
      totalEdited,
      now,
      draft.category
    );

  const nextEmailStatus =
    review.action === "escalate_expert" ? "escalated" : "sent";
  db.db
    .prepare("UPDATE emails SET status = ?, updated_at = ? WHERE email_id = ?")
    .run(nextEmailStatus, now, review.emailId);

  db.logAudit("email_reviewed", review.emailId, {
    feedbackId,
    category: draft.category,
    action: review.action,
    wasEdited,
    nextConsecutive,
    autonomyEligible,
  });

  const autonomyState = db
    .getAutonomyStates()
    .find((s) => s.category === draft.category)!;

  return {
    feedbackId,
    emailId: review.emailId,
    category: draft.category,
    wasEdited,
    action: review.action,
    autonomyState,
    duplicatePrevented: false,
  };
}

export function setCategoryAutonomyEnabled(
  db: InboxDB,
  category: EmailCategory,
  enabled: boolean
): CategoryAutonomyState {
  const state = db.getAutonomyStates().find((s) => s.category === category);
  if (!state) {
    throw new Error(`Unknown category: ${category}`);
  }
  if (enabled) {
    if (state.safetyLocked) {
      throw new Error(`Autonomy locked for ${category}: ${state.lockReason}`);
    }
    if (!state.autonomyEligible) {
      throw new Error(
        `Category ${category} requires ${state.threshold} consecutive unedited approvals (currently ${state.consecutiveUnedited}).`
      );
    }
  }
  db.db
    .prepare("UPDATE category_autonomy SET autonomy_enabled = ?, last_updated_at = ? WHERE category = ?")
    .run(enabled ? 1 : 0, new Date().toISOString(), category);
  db.logAudit("autonomy_toggled", category, { enabled });
  return db.getAutonomyStates().find((s) => s.category === category)!;
}
