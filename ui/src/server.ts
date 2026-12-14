import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import dotenv from "dotenv";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const UI_ROOT = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(UI_ROOT, "..");
dotenv.config({ path: path.join(REPO_ROOT, ".env") });

const UI_PORT = Number(process.env.PORT ?? process.env.UI_PORT ?? "3000");
const UI_HOST = process.env.UI_HOST ?? "0.0.0.0";
const TARGETS: Record<string, string> = {
  "/api/kb": `http://127.0.0.1:${process.env.TASK1_PORT ?? "8001"}`,
  "/api/inbox": `http://127.0.0.1:${process.env.TASK2_PORT ?? "8002"}`,
  "/api/scope": `http://127.0.0.1:${process.env.TASK3_PORT ?? "8003"}`,
};

async function proxyRequest(
  req: http.IncomingMessage,
  res: http.ServerResponse,
  prefix: string,
  targetBase: string
): Promise<void> {
  const reqUrl = new URL(req.url ?? "/", `http://127.0.0.1:${UI_PORT}`);
  const downstreamPath = reqUrl.pathname.slice(prefix.length) + reqUrl.search;
  const targetUrl = `${targetBase}${downstreamPath || "/"}`;

  const chunks: Buffer[] = [];
  for await (const ch of req) {
    chunks.push(Buffer.isBuffer(ch) ? ch : Buffer.from(ch));
  }
  const body = chunks.length > 0 ? Buffer.concat(chunks) : undefined;

  try {
    const upstream = await fetch(targetUrl, {
      method: req.method,
      headers: {
        "Content-Type": (req.headers["content-type"] as string) ?? "application/json",
      },
      body: req.method === "GET" || req.method === "HEAD" ? undefined : body,
    });

    const contentType = upstream.headers.get("content-type") ?? "application/json";
    const buf = Buffer.from(await upstream.arrayBuffer());
    res.writeHead(upstream.status, { "Content-Type": contentType });
    res.end(buf);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    res.writeHead(503, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: `Downstream service unavailable: ${msg}` }));
  }
}

function serveStatic(res: http.ServerResponse, filePath: string, contentType: string): void {
  if (!fs.existsSync(filePath)) {
    res.writeHead(404, { "Content-Type": "text/plain" });
    res.end("Not found");
    return;
  }
  res.writeHead(200, { "Content-Type": contentType });
  fs.createReadStream(filePath).pipe(res);
}

const server = http.createServer((req, res) => {
  const urlPath = (req.url ?? "/").split("?")[0] ?? "/";

  for (const [prefix, target] of Object.entries(TARGETS)) {
    if (urlPath.startsWith(prefix)) {
      void proxyRequest(req, res, prefix, target);
      return;
    }
  }

  if (urlPath === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: "ok", service: "unified-ui", port: UI_PORT }));
    return;
  }
  if (urlPath === "/" || urlPath === "/index.html") {
    serveStatic(res, path.join(UI_ROOT, "public", "index.html"), "text/html; charset=utf-8");
    return;
  }
  if (urlPath === "/styles.css") {
    serveStatic(res, path.join(UI_ROOT, "public", "styles.css"), "text/css; charset=utf-8");
    return;
  }
  if (urlPath === "/client.js") {
    serveStatic(res, path.join(UI_ROOT, "dist", "client.js"), "application/javascript; charset=utf-8");
    return;
  }

  res.writeHead(404, { "Content-Type": "text/plain" });
  res.end("Not found");
});

server.listen(UI_PORT, UI_HOST, () => {
  console.log(`Unified UI running at http://${UI_HOST}:${UI_PORT}`);
});
