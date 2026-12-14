import { z } from "zod";
import { config } from "../config.js";
import { KnowledgeSourceSchema, type KnowledgeQueryResult } from "../types.js";

const Task1ResponseSchema = z.object({
  request_id: z.string(),
  question: z.string(),
  answer: z.string(),
  status: z.enum(["answered", "insufficient_evidence"]),
  sources: z.array(KnowledgeSourceSchema).default([]),
  confidence: z.number(),
  needs_human: z.boolean(),
  escalation_id: z.string().nullable().optional(),
  usage: z
    .object({
      latency_ms: z.number().default(0),
    })
    .optional(),
});

export class KnowledgeBrainClient {
  private readonly baseUrl: string;
  private readonly apiKey: string;
  private readonly timeoutMs: number;

  constructor(
    baseUrl: string = config.kbApiUrl,
    apiKey: string = config.kbApiKey,
    timeoutMs: number = config.kbTimeoutMs
  ) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.apiKey = apiKey;
    this.timeoutMs = timeoutMs;
  }

  public async query(
    question: string,
    options: { topK?: number; autoEscalate?: boolean; caller?: string } = {}
  ): Promise<KnowledgeQueryResult> {
    const start = performance.now();
    const maxAttempts = 2;

    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), this.timeoutMs);
      try {
        const headers: Record<string, string> = {
          "Content-Type": "application/json",
        };
        if (this.apiKey) {
          headers["X-API-Key"] = this.apiKey;
        }

        const resp = await fetch(`${this.baseUrl}/query`, {
          method: "POST",
          headers,
          body: JSON.stringify({
            question,
            top_k: options.topK ?? 5,
            search_mode: "hybrid_rerank",
            auto_escalate: options.autoEscalate ?? false,
            caller: options.caller ?? "task2-inbox-agent",
          }),
          signal: controller.signal,
        });
        clearTimeout(timer);

        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status} from Knowledge Brain`);
        }

        const json = await resp.json();
        const parsed = Task1ResponseSchema.parse(json);
        return {
          ok: true,
          status: parsed.status,
          answer: parsed.answer,
          sources: parsed.sources,
          confidence: parsed.confidence,
          needsHuman: parsed.needs_human,
          escalationId: parsed.escalation_id ?? null,
          latencyMs: parsed.usage?.latency_ms ?? Math.round(performance.now() - start),
        };
      } catch (err) {
        clearTimeout(timer);
        if (attempt === maxAttempts) {
          const reason = err instanceof Error ? err.message : String(err);
          return {
            ok: false,
            unavailableReason: `Knowledge Brain unavailable (${reason})`,
            status: "unavailable",
            answer: "",
            sources: [],
            confidence: 0,
            needsHuman: true,
            escalationId: null,
            latencyMs: Math.round(performance.now() - start),
          };
        }
      }
    }

    return {
      ok: false,
      unavailableReason: "Knowledge Brain unavailable",
      status: "unavailable",
      answer: "",
      sources: [],
      confidence: 0,
      needsHuman: true,
      escalationId: null,
      latencyMs: Math.round(performance.now() - start),
    };
  }
}
