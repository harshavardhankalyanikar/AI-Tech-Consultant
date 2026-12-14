import { z } from "zod";

export const EmailCategorySchema = z.enum([
  "how_to",
  "troubleshooting",
  "project_request",
  "refund_cancellation",
  "complaint",
  "quote_request",
  "follow_up",
]);
export type EmailCategory = z.infer<typeof EmailCategorySchema>;

export const RiskLevelSchema = z.enum(["low", "moderate", "high", "critical"]);
export type RiskLevel = z.infer<typeof RiskLevelSchema>;

export const UrgencySchema = z.enum(["low", "normal", "high", "urgent"]);
export type Urgency = z.infer<typeof UrgencySchema>;

export const KnowledgeSourceSchema = z.object({
  article_id: z.string(),
  title: z.string(),
  url: z.string(),
  section_heading: z.string().default(""),
  relevance: z.number(),
  snippet: z.string().default(""),
});
export type KnowledgeSource = z.infer<typeof KnowledgeSourceSchema>;

export const KnowledgeQueryResultSchema = z.object({
  ok: z.boolean(),
  unavailableReason: z.string().optional(),
  status: z.enum(["answered", "insufficient_evidence", "unavailable"]),
  answer: z.string(),
  sources: z.array(KnowledgeSourceSchema),
  confidence: z.number(),
  needsHuman: z.boolean(),
  escalationId: z.string().nullable().optional(),
  latencyMs: z.number(),
});
export type KnowledgeQueryResult = z.infer<typeof KnowledgeQueryResultSchema>;

export const ClassificationResultSchema = z.object({
  category: EmailCategorySchema,
  urgency: UrgencySchema,
  riskLevel: RiskLevelSchema,
  injectionDetected: z.boolean(),
  rationale: z.string(),
  model: z.string(),
  inputTokens: z.number().default(0),
  outputTokens: z.number().default(0),
  costUsd: z.number().default(0),
});
export type ClassificationResult = z.infer<typeof ClassificationResultSchema>;

export const DraftOutputSchema = z.object({
  emailId: z.string(),
  category: EmailCategorySchema,
  urgency: UrgencySchema,
  riskLevel: RiskLevelSchema,
  summary: z.string().min(5),
  suggestedReply: z.string().min(10),
  evidence: z.array(KnowledgeSourceSchema),
  kbStatus: z.enum(["answered", "insufficient_evidence", "unavailable"]),
  escalationId: z.string().nullable(),
  requiresHumanApproval: z.boolean(),
  autoSendEligible: z.boolean(),
  suggestedNextAction: z.string(),
  policyFlags: z.array(z.string()),
  promptVersion: z.string(),
  model: z.string(),
  executionMode: z.enum(["claude", "offline_grounded"]),
  latencyMs: z.number(),
  costUsd: z.number(),
});
export type DraftOutput = z.infer<typeof DraftOutputSchema>;

export const ReviewActionSchema = z.object({
  emailId: z.string().min(1),
  action: z.enum(["approve", "edit_and_send", "reject_and_replace", "escalate_expert"]),
  finalReply: z.string().min(1),
  reviewerName: z.string().min(1).default("Support Reviewer"),
  correctionReason: z.string().default(""),
  idempotencyKey: z.string().optional(),
});
export type ReviewAction = z.infer<typeof ReviewActionSchema>;

export interface SeedCustomerEmail {
  emailId: string;
  senderName: string;
  senderEmail: string;
  subject: string;
  body: string;
  split: "dev" | "held_out";
  expectedCategory: EmailCategory;
  expectedRisk: RiskLevel;
  shouldEscalateOrHold: boolean;
  expectedFacts: string[];
}

export interface CategoryAutonomyState {
  category: EmailCategory;
  consecutiveUnedited: number;
  threshold: number;
  autonomyEligible: boolean;
  autonomyEnabled: boolean;
  safetyLocked: boolean;
  lockReason: string | null;
  totalReviewed: number;
  totalEdited: number;
  lastUpdatedAt: string;
}

export const SAFETY_LOCKED_CATEGORIES: Record<EmailCategory, string | null> = {
  how_to: null,
  troubleshooting: null,
  follow_up: null,
  project_request: "Scope and technical feasibility require human review.",
  refund_cancellation: "Financial refunds and account cancellations require Billing Manager approval.",
  complaint: "Customer complaints carry reputation risk and require human review.",
  quote_request: "Commercial pricing commitments require human approval.",
};
