import http from "node:http";
import { z } from "zod";
import { config } from "./config.js";
import { InboxDB } from "./db.js";
import { generateEmailDraft } from "./drafting/drafter.js";
import { listPromptVersions, seedPromptVersions } from "./drafting/prompts.js";
import { CUSTOMER_EMAIL_DATASET } from "./email/dataset.js";
import { analyzeFeedbackForLearning, promoteOrRollbackPrompt } from "./feedback/learner.js";
import { recordReviewAndUpdateAutonomy, setCategoryAutonomyEnabled } from "./feedback/store.js";
import { KnowledgeBrainClient } from "./knowledge-client/client.js";
import {
  DraftOutputSchema,
  EmailCategorySchema,
  ReviewActionSchema,
  type DraftOutput,
} from "./types.js";

const IncomingEmailSchema = z.object({
  senderName: z.string().min(1),
  senderEmail: z.string().email(),
  subject: z.string().min(2),
  body: z.string().min(5),
});

export function seedInboxEmails(db: InboxDB): void {
  seedPromptVersions(db);
  const countRow = db.db.prepare("SELECT COUNT(*) AS cnt FROM emails").get() as { cnt: number };
  if (countRow.cnt > 0) return;

  const stmt = db.db.prepare(`
    INSERT INTO emails (
      email_id, sender_name, sender_email, subject, body, split,
      expected_category, expected_risk, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
  `);
  const now = new Date().toISOString();
  for (const em of CUSTOMER_EMAIL_DATASET) {
    stmt.run(
      em.emailId,
      em.senderName,
      em.senderEmail,
      em.subject,
      em.body,
      em.split,
      em.expectedCategory,
      em.expectedRisk,
      now,
      now
    );
  }
}

function sendJson(res: http.ServerResponse, status: number, payload: unknown): void {
  res.writeHead(status, {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  });
  res.end(JSON.stringify(payload));
}

async function readJsonBody(req: http.IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  const raw = Buffer.concat(chunks).toString("utf-8").trim();
  return raw ? JSON.parse(raw) : {};
}

export function createInboxServer(db: InboxDB, kbClient: KnowledgeBrainClient): http.Server {
  seedInboxEmails(db);

  return http.createServer(async (req, res) => {
    const method = req.method ?? "GET";
    const reqUrl = new URL(req.url ?? "/", `http://127.0.0.1:${config.port}`);
    const pathname = reqUrl.pathname;

    if (method === "OPTIONS") {
      sendJson(res, 204, {});
      return;
    }

    try {
      if (method === "GET" && pathname === "/health") {
        const countRow = db.db.prepare("SELECT COUNT(*) AS cnt FROM emails").get() as { cnt: number };
        sendJson(res, 200, {
          status: "ok",
          service: "task2-inbox-agent",
          totalEmails: countRow.cnt,
          kbApiUrl: config.kbApiUrl,
          claudeConfigured: Boolean(config.anthropicApiKey),
        });
        return;
      }

      if (method === "GET" && pathname === "/emails") {
        const splitFilter = reqUrl.searchParams.get("split");
        const rows = (
          splitFilter
            ? db.db.prepare("SELECT * FROM emails WHERE split = ? ORDER BY email_id").all(splitFilter)
            : db.db.prepare("SELECT * FROM emails ORDER BY email_id").all()
        ) as Array<Record<string, unknown>>;

        const items = rows.map((r) => ({
          emailId: String(r.email_id),
          senderName: String(r.sender_name),
          senderEmail: String(r.sender_email),
          subject: String(r.subject),
          body: String(r.body),
          split: String(r.split),
          expectedCategory: r.expected_category ? String(r.expected_category) : null,
          status: String(r.status),
          latestDraft: r.latest_draft_json ? JSON.parse(String(r.latest_draft_json)) : null,
          updatedAt: String(r.updated_at),
        }));
        sendJson(res, 200, items);
        return;
      }

      if (method === "POST" && pathname === "/emails") {
        const body = IncomingEmailSchema.parse(await readJsonBody(req));
        const emailId = `EM-CUSTOM-${Date.now().toString(36).toUpperCase()}`;
        const now = new Date().toISOString();
        db.db
          .prepare(
            `INSERT INTO emails (
              email_id, sender_name, sender_email, subject, body, split, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'live', 'pending', ?, ?)`
          )
          .run(emailId, body.senderName, body.senderEmail, body.subject, body.body, now, now);
        sendJson(res, 201, { emailId, status: "pending" });
        return;
      }

      const draftMatch = pathname.match(/^\/emails\/([^/]+)\/draft$/);
      if (method === "POST" && draftMatch) {
        const emailId = decodeURIComponent(draftMatch[1]!);
        const row = db.db.prepare("SELECT * FROM emails WHERE email_id = ?").get(emailId) as
          | Record<string, unknown>
          | undefined;
        if (!row) {
          sendJson(res, 404, { error: "Email not found" });
          return;
        }
        const rawBody = (await readJsonBody(req)) as { model?: string };
        const draft = await generateEmailDraft(db, kbClient, {
          emailId,
          senderName: String(row.sender_name),
          subject: String(row.subject),
          body: String(row.body),
          modelOverride: rawBody.model,
        });
        sendJson(res, 200, draft);
        return;
      }

      const reviewMatch = pathname.match(/^\/emails\/([^/]+)\/review$/);
      if (method === "POST" && reviewMatch) {
        const emailId = decodeURIComponent(reviewMatch[1]!);
        const row = db.db.prepare("SELECT * FROM emails WHERE email_id = ?").get(emailId) as
          | Record<string, unknown>
          | undefined;
        if (!row || !row.latest_draft_json) {
          sendJson(res, 404, { error: "Email or draft not found; generate a draft first" });
          return;
        }
        const payload = (await readJsonBody(req)) as Record<string, unknown>;
        const review = ReviewActionSchema.parse({ ...payload, emailId });
        const draft: DraftOutput = DraftOutputSchema.parse(JSON.parse(String(row.latest_draft_json)));
        const outcome = recordReviewAndUpdateAutonomy(db, review, draft);
        sendJson(res, 200, outcome);
        return;
      }

      if (method === "GET" && pathname === "/autonomy") {
        sendJson(res, 200, db.getAutonomyStates());
        return;
      }

      const autoMatch = pathname.match(/^\/autonomy\/([^/]+)$/);
      if (method === "POST" && autoMatch) {
        const category = EmailCategorySchema.parse(decodeURIComponent(autoMatch[1]!));
        const body = z.object({ enabled: z.boolean() }).parse(await readJsonBody(req));
        const updated = setCategoryAutonomyEnabled(db, category, body.enabled);
        sendJson(res, 200, updated);
        return;
      }

      if (method === "GET" && pathname === "/feedback") {
        const rows = db.db
          .prepare("SELECT * FROM feedback_records ORDER BY created_at DESC LIMIT 50")
          .all() as Array<Record<string, unknown>>;
        sendJson(res, 200, {
          insights: analyzeFeedbackForLearning(db),
          recentFeedback: rows,
        });
        return;
      }

      if (method === "GET" && pathname === "/prompts") {
        sendJson(res, 200, listPromptVersions(db));
        return;
      }

      if (method === "POST" && pathname === "/prompts/activate") {
        const body = z.object({ version: z.string().min(1) }).parse(await readJsonBody(req));
        const active = promoteOrRollbackPrompt(db, body.version);
        sendJson(res, 200, active);
        return;
      }

      sendJson(res, 404, { error: "Not found" });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      sendJson(res, 400, { error: msg });
    }
  });
}

const isMain = process.argv[1]?.endsWith("index.ts") || process.argv[1]?.endsWith("index.js");
if (isMain) {
  const db = new InboxDB(config.dbPath);
  const kbClient = new KnowledgeBrainClient();
  const server = createInboxServer(db, kbClient);
  server.listen(config.port, "127.0.0.1", () => {
    console.log(`Task 2 Inbox Agent listening on http://127.0.0.1:${config.port}`);
  });
}
