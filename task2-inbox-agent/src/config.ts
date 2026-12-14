import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const ROOT_DIR = path.resolve(__dirname, "..", "..");
dotenv.config({ path: path.join(ROOT_DIR, ".env") });

export const config = {
  anthropicApiKey: (process.env.ANTHROPIC_API_KEY ?? "").trim(),
  primaryModel: process.env.CLAUDE_PRIMARY_MODEL ?? "claude-sonnet-4-5-20250929",
  fastModel: process.env.CLAUDE_FAST_MODEL ?? "claude-haiku-4-5-20251001",
  port: Number(process.env.TASK2_PORT ?? "8002"),
  kbApiUrl: (process.env.KB_API_URL ?? "http://127.0.0.1:8001").replace(/\/+$/, ""),
  kbApiKey: (process.env.KB_API_KEY ?? "").trim(),
  dbPath: path.resolve(ROOT_DIR, process.env.INBOX_DB_PATH ?? "task2-inbox-agent/data/inbox_agent.db"),
  autonomyThreshold: Number(process.env.INBOX_AUTONOMY_THRESHOLD ?? "20"),
  kbTimeoutMs: Number(process.env.KB_TIMEOUT_MS ?? "8000"),
} as const;

export const MODEL_RATES_USD_PER_MTOK: Record<string, { input: number; output: number }> = {
  "claude-sonnet-4-5-20250929": { input: 3.0, output: 15.0 },
  "claude-haiku-4-5-20251001": { input: 0.8, output: 4.0 },
};

export function estimateCostUsd(model: string, inputTokens: number, outputTokens: number): number {
  const rate = MODEL_RATES_USD_PER_MTOK[model] ?? { input: 3.0, output: 15.0 };
  return Number(((inputTokens / 1_000_000) * rate.input + (outputTokens / 1_000_000) * rate.output).toFixed(6));
}
