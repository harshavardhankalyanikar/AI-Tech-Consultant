# Task 1 Knowledge Brain — API Contract (`v1.0.0`)

Base URL (default): `http://127.0.0.1:8001`
Interactive OpenAPI Docs: `http://127.0.0.1:8001/docs`
Optional Auth Header: `X-API-Key: <KB_API_KEY>` (required only if `KB_API_KEY` is set in `.env`)

Downstream applications (**Task 2 Inbox Agent** and **Task 3 Meeting-to-Scope**) must call this API over HTTP rather than importing Task 1 modules.

---

## Endpoints

### 1. `GET /health`
Returns service readiness and index counts.

Response (`200 OK`):
```json
{
  "status": "ok",
  "service": "task1-knowledge-brain",
  "active_articles": 15,
  "total_chunks": 26,
  "total_images": 4,
  "open_escalations": 0,
  "claude_configured": false
}
```

### 2. `POST /query`
Retrieves relevant article chunks and screenshot descriptions using hybrid vector + SQLite FTS5 search, synthesizes a grounded answer, cites sources, or abstains and creates a human escalation.

Request:
```json
{
  "question": "What button text activates live payments in Stripe gateway setup?",
  "top_k": 5,
  "search_mode": "hybrid_rerank",
  "model": null,
  "include_images": true,
  "auto_escalate": true,
  "caller": "task2-inbox-agent"
}
```

Response (`200 OK`):
```json
{
  "request_id": "kb-a1b2c3d4e5",
  "question": "What button text activates live payments in Stripe gateway setup?",
  "answer": "...",
  "status": "answered",
  "sources": [
    {
      "article_id": "art-...",
      "title": "Connecting Stripe and PayPal Payment Gateways",
      "url": "https://support.brilliantdirectories.com/support/solutions/articles/1200001002-configure-stripe-and-paypal-gateways",
      "category": "Payments & Billing",
      "folder": "Payment Gateways",
      "section_heading": "Activation Steps",
      "relevance": 0.84,
      "snippet": "..."
    }
  ],
  "images": [
    {
      "image_id": "img-...",
      "article_id": "art-...",
      "article_title": "Connecting Stripe and PayPal Payment Gateways",
      "image_url": "https://support.brilliantdirectories.com/assets/stripe-gateway-screen.svg",
      "local_url": "/images/img-...",
      "description": "Screenshot in 'Connecting Stripe and PayPal Payment Gateways'...",
      "nearby_text": "...",
      "uncertain": false
    }
  ],
  "confidence": 0.86,
  "needs_human": false,
  "escalation_id": null,
  "uncertainty_notes": [],
  "usage": {
    "model": "claude-sonnet-4-5-20250929",
    "mode": "offline_extractive",
    "search_mode": "hybrid_rerank",
    "input_tokens": 0,
    "output_tokens": 0,
    "estimated_cost_usd": 0.0,
    "latency_ms": 14.2,
    "retries": 0
  }
}
```

Abstention behavior: When retrieval relevance or domain term coverage falls below threshold, `status` is `"insufficient_evidence"`, `needs_human` is `true`, and `escalation_id` contains the created ticket ID (if `auto_escalate` is `true`).

### 3. `POST /ingestion/run`
Starts or resumes a polite, checkpointed crawl (`mode: "seed" | "live"`).
```json
{
  "mode": "live",
  "max_pages": 25,
  "resume": true,
  "chunk_strategy": "heading_aware",
  "simulate_interrupt_after": null
}
```

### 4. `GET /ingestion/status`
Returns latest run status (`running`, `interrupted`, `completed`, `idle`) and counts (`added`, `updated`, `unchanged`, `removed`, `failed`, `active_articles`, `total_chunks`, `total_images`).

### 5. `POST /ingestion/daily-check`
Query params: `mode=seed|live`, `max_pages=100`. Compares sitemap against manifest, updates changed articles, and deactivates removed articles.

### 6. `POST /ingestion/rollback/{run_id}`
Restores article snapshots captured prior to `run_id`.

### 7. `GET /articles`, `GET /articles/{article_id}`, `GET /images/{image_id}`
Inspect normalized articles, chunks, image metadata, and cached screenshot binaries.

### 8. `GET /escalations`, `POST /escalations`, `POST /escalations/{id}/resolve`
Create or resolve human expert escalations. Resolving with `universal_fact: true` and `approve_for_retrieval: true` promotes the verified answer into the searchable knowledge store.
