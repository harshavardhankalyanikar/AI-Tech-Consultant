type Json = Record<string, any>;

function el<T extends HTMLElement = HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`Missing element #${id}`);
  return node as T;
}

function escapeHtml(str: unknown): string {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function apiFetch(url: string, init?: RequestInit): Promise<any> {
  const resp = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  const data = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
  if (!resp.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d: any) => d.msg || JSON.stringify(d)).join("; ")
      : data.detail;
    throw new Error(detail || data.error || `HTTP ${resp.status}`);
  }
  return data;
}

// --- TAB SWITCHING ---
document.querySelectorAll<HTMLButtonElement>(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    el(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// --- HEALTH BAR ---
async function refreshHealth() {
  const bar = el("health-bar");
  const checks = [
    { name: "Task 1 KB", url: "/api/kb/health" },
    { name: "Task 2 Inbox", url: "/api/inbox/health" },
    { name: "Task 3 Scope", url: "/api/scope/health" },
  ];
  const pills = await Promise.all(
    checks.map(async (c) => {
      try {
        const d = await apiFetch(c.url);
        const mode = d.claude_configured || d.claudeConfigured ? "Claude Live" : "Offline Grounded";
        return `<span class="pill ok">${c.name}: OK (${mode})</span>`;
      } catch {
        return `<span class="pill down">${c.name}: OFFLINE</span>`;
      }
    })
  );
  bar.innerHTML = pills.join("");
}

// --- TAB 1: KNOWLEDGE BRAIN ---
async function loadKbStatusAndEscalations() {
  try {
    const st = await apiFetch("/api/kb/ingestion/status");
    el("kb-ingestion-status").innerHTML =
      `Status: <strong>${escapeHtml(st.status)}</strong> · Articles: <strong>${st.active_articles}</strong> · Chunks: <strong>${st.total_chunks}</strong> · Images: <strong>${st.total_images}</strong>`;
  } catch (e: any) {
    el("kb-ingestion-status").innerHTML = `<span class="badge danger">Knowledge Brain Unavailable</span> ${escapeHtml(e.message)}`;
  }

  try {
    const list: Json[] = await apiFetch("/api/kb/escalations");
    const container = el("kb-escalations-list");
    if (list.length === 0) {
      container.innerHTML = `<div class="muted">No escalations yet. Ask an unanswerable question to test escalation.</div>`;
      return;
    }
    container.innerHTML = list
      .map((esc) => {
        const isOpen = esc.status === "open";
        return `
        <div class="item-card">
          <div><span class="badge ${isOpen ? "warn" : "ok"}">${escapeHtml(esc.status)}</span> <strong>${escapeHtml(esc.escalation_id)}</strong> (${escapeHtml(esc.caller)})</div>
          <div style="margin:4px 0;">${escapeHtml(esc.question)}</div>
          <div class="muted">${escapeHtml(esc.reason)}</div>
          ${
            isOpen
              ? `<div class="row" style="margin-top:6px;">
                   <input id="esc-ans-${esc.escalation_id}" type="text" placeholder="Enter verified expert answer..." />
                   <button class="primary resolve-esc-btn" data-esc-id="${esc.escalation_id}">Resolve &amp; Promote</button>
                 </div>`
              : `<div class="status-strip"><strong>Expert (${escapeHtml(esc.expert_name)}):</strong> ${escapeHtml(esc.expert_answer)}</div>`
          }
        </div>`;
      })
      .join("");

    container.querySelectorAll<HTMLButtonElement>(".resolve-esc-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = b.dataset.escId!;
        const ans = el<HTMLInputElement>(`esc-ans-${id}`).value.trim();
        if (!ans) return alert("Please enter an expert answer.");
        try {
          await apiFetch(`/api/kb/escalations/${id}/resolve`, {
            method: "POST",
            body: JSON.stringify({
              expert_name: "Senior Consultant",
              answer: ans,
              universal_fact: true,
              approve_for_retrieval: true,
            }),
          });
          await loadKbStatusAndEscalations();
          await refreshHealth();
        } catch (e: any) {
          alert(`Failed to resolve escalation: ${e.message}`);
        }
      });
    });
  } catch {
    el("kb-escalations-list").innerHTML = `<div class="muted">Could not load escalations.</div>`;
  }
}

async function askKb(question: string) {
  const box = el("kb-answer-box");
  box.innerHTML = "Searching Knowledge Brain...";
  try {
    const res: Json = await apiFetch("/api/kb/query", {
      method: "POST",
      body: JSON.stringify({ question, search_mode: "hybrid_rerank", caller: "ui-chat" }),
    });
    const badge = res.status === "answered" ? `<span class="badge ok">answered</span>` : `<span class="badge warn">insufficient_evidence</span>`;
    const sourcesHtml = (res.sources || [])
      .map(
        (s: Json) =>
          `<li><a href="${escapeHtml(s.url)}" target="_blank">${escapeHtml(s.title)}</a> (${escapeHtml(s.section_heading)}) — relevance ${s.relevance}</li>`
      )
      .join("");
    const imgsHtml = (res.images || [])
      .map(
        (im: Json) => `
        <div style="margin-top:8px;">
          <div class="muted"><strong>Screenshot ${escapeHtml(im.image_id)}:</strong> ${escapeHtml(im.description)}</div>
          <img class="img-preview" src="/api/kb${escapeHtml(im.local_url)}" alt="${escapeHtml(im.image_id)}" />
        </div>`
      )
      .join("");

    box.innerHTML = `
      <div>${badge} <span class="badge">confidence: ${res.confidence}</span> <span class="badge">${escapeHtml(res.usage?.mode)} · ${res.usage?.latency_ms}ms</span></div>
      <div style="margin:8px 0; white-space:pre-wrap;">${escapeHtml(res.answer)}</div>
      ${sourcesHtml ? `<strong>Sources:</strong><ul>${sourcesHtml}</ul>` : ""}
      ${imgsHtml}
    `;
    await loadKbStatusAndEscalations();
    await refreshHealth();
  } catch (e: any) {
    box.innerHTML = `<span class="badge danger">Knowledge Service Unavailable</span> ${escapeHtml(e.message)}`;
  }
}

document.querySelectorAll<HTMLButtonElement>("[data-kb-q]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const q = btn.dataset.kbQ!;
    el<HTMLInputElement>("kb-question").value = q;
    void askKb(q);
  });
});

el("kb-ask-btn").addEventListener("click", () => {
  const q = el<HTMLInputElement>("kb-question").value.trim();
  if (q) void askKb(q);
});
el("kb-daily-btn").addEventListener("click", async () => {
  await apiFetch("/api/kb/ingestion/daily-check", { method: "POST" });
  await loadKbStatusAndEscalations();
});
el("kb-live-btn").addEventListener("click", async () => {
  el("kb-ingestion-status").innerHTML = "Running polite live crawl on Brilliant Directories sitemap (up to 20 pages)...";
  try {
    await apiFetch("/api/kb/ingestion/run", {
      method: "POST",
      body: JSON.stringify({ mode: "live", max_pages: 20, resume: true }),
    });
    await loadKbStatusAndEscalations();
    await refreshHealth();
  } catch (e: any) {
    el("kb-ingestion-status").innerHTML = `<span class="badge danger">Live Crawl Failed</span> ${escapeHtml(e.message)}`;
  }
});
el("kb-refresh-esc-btn").addEventListener("click", () => void loadKbStatusAndEscalations());

// --- TAB 2: INBOX AGENT ---
let cachedEmails: Json[] = [];
let selectedEmailId: string | null = null;

async function loadInboxData() {
  try {
    const filter = el<HTMLSelectElement>("inbox-filter").value;
    const qs = filter === "all" ? "" : `?split=${encodeURIComponent(filter)}`;
    cachedEmails = await apiFetch(`/api/inbox/emails${qs}`);
    const listEl = el("inbox-list");
    listEl.innerHTML = cachedEmails
      .map(
        (em) => `
      <div class="item-card ${em.emailId === selectedEmailId ? "selected" : ""}" data-email-id="${escapeHtml(em.emailId)}">
        <div>
          <span class="badge ${em.status === "sent" || em.status === "auto_sent" ? "ok" : em.status === "drafted" ? "warn" : ""}">${escapeHtml(em.status)}</span>
          <span class="badge">${escapeHtml(em.split)}</span>
          <strong>${escapeHtml(em.emailId)}</strong>
        </div>
        <div style="margin-top:4px; font-weight:600;">${escapeHtml(em.subject)}</div>
        <div class="muted">${escapeHtml(em.senderName)} (${escapeHtml(em.senderEmail)})</div>
      </div>`
      )
      .join("");

    listEl.querySelectorAll<HTMLElement>("[data-email-id]").forEach((card) => {
      card.addEventListener("click", () => {
        selectedEmailId = card.dataset.emailId!;
        renderSelectedEmail();
        void loadInboxData();
      });
    });

    const autonomy: Json[] = await apiFetch("/api/inbox/autonomy");
    el("autonomy-table").innerHTML = `
      <table>
        <thead><tr><th>Category</th><th>Streak</th><th>Status</th></tr></thead>
        <tbody>
          ${autonomy
            .map((a) => {
              const st = a.safetyLocked
                ? `<span class="badge danger">Locked</span>`
                : a.autonomyEnabled
                  ? `<span class="badge ok">Auto-Send ON</span>`
                  : a.autonomyEligible
                    ? `<button class="toggle-auto-btn" data-cat="${escapeHtml(a.category)}" data-en="true">Enable Auto</button>`
                    : `<span class="badge">Manual</span>`;
              return `<tr><td>${escapeHtml(a.category)}</td><td>${a.consecutiveUnedited} / ${a.threshold}</td><td>${st}</td></tr>`;
            })
            .join("")}
        </tbody>
      </table>`;

    el("autonomy-table").querySelectorAll<HTMLButtonElement>(".toggle-auto-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        await apiFetch(`/api/inbox/autonomy/${b.dataset.cat}`, {
          method: "POST",
          body: JSON.stringify({ enabled: b.dataset.en === "true" }),
        });
        await loadInboxData();
      });
    });

    const prompts: Json[] = await apiFetch("/api/inbox/prompts");
    el("prompt-versions-box").innerHTML = prompts
      .map(
        (p) => `
        <div class="status-strip">
          <strong>${escapeHtml(p.version)}</strong> ${p.isActive ? '<span class="badge ok">ACTIVE</span>' : `<button class="activate-prompt-btn" data-ver="${escapeHtml(p.version)}">Activate</button>`}
          <div class="muted">${escapeHtml(p.notes)}</div>
        </div>`
      )
      .join("");
    el("prompt-versions-box").querySelectorAll<HTMLButtonElement>(".activate-prompt-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        await apiFetch("/api/inbox/prompts/activate", {
          method: "POST",
          body: JSON.stringify({ version: b.dataset.ver }),
        });
        await loadInboxData();
      });
    });

    const fb = await apiFetch("/api/inbox/feedback");
    el("feedback-insights-box").innerHTML =
      `Reviewed: <strong>${fb.insights.totalReviews}</strong> · Edited: <strong>${fb.insights.editedCount}</strong> (${Math.round(fb.insights.editRate * 100)}%)<br/>${escapeHtml(fb.insights.recommendation)}`;
  } catch (e: any) {
    el("inbox-list").innerHTML = `<span class="badge danger">Inbox Service Unavailable</span> ${escapeHtml(e.message)}`;
  }
}

function renderSelectedEmail() {
  const box = el("inbox-detail");
  const em = cachedEmails.find((e) => e.emailId === selectedEmailId);
  if (!em) return;
  const d = em.latestDraft;
  const flagsHtml = d?.policyFlags?.length
    ? d.policyFlags.map((f: string) => `<span class="badge danger">${escapeHtml(f)}</span>`).join("")
    : "";
  const evHtml = (d?.evidence || [])
    .map((s: Json) => `<li>${escapeHtml(s.title)} — rel ${s.relevance}</li>`)
    .join("");

  box.innerHTML = `
    <div><strong>${escapeHtml(em.subject)}</strong></div>
    <div class="muted">From: ${escapeHtml(em.senderName)} &lt;${escapeHtml(em.senderEmail)}&gt;</div>
    <pre>${escapeHtml(em.body)}</pre>
    <div class="row">
      <button id="gen-draft-btn" class="primary">Generate Draft (Calls Task 1 API)</button>
    </div>
    ${
      d
        ? `
      <div style="margin-top:8px;">
        <span class="badge ok">${escapeHtml(d.category)}</span>
        <span class="badge warn">risk: ${escapeHtml(d.riskLevel)}</span>
        <span class="badge">KB: ${escapeHtml(d.kbStatus)}</span>
        <span class="badge">${escapeHtml(d.promptVersion)} · ${d.latencyMs}ms</span>
        ${flagsHtml}
      </div>
      <h3>Suggested Reply</h3>
      <textarea id="draft-reply-editor" rows="8">${escapeHtml(d.suggestedReply)}</textarea>
      <div class="row">
        <input id="correction-reason" type="text" placeholder="Optional correction reason (e.g., too verbose, missing link)..." />
      </div>
      <div class="btn-group">
        <button id="rev-approve-btn" class="success">Approve &amp; Send</button>
        <button id="rev-edit-btn" class="primary">Edit &amp; Send</button>
        <button id="rev-escalate-btn" class="danger">Escalate to Expert</button>
      </div>
      ${evHtml ? `<h3>Task 1 Retrieved Evidence</h3><ul>${evHtml}</ul>` : ""}
      `
        : `<div class="muted">Click "Generate Draft" to classify and retrieve product facts from Task 1.</div>`
    }
  `;

  el("gen-draft-btn").addEventListener("click", async () => {
    await apiFetch(`/api/inbox/emails/${encodeURIComponent(em.emailId)}/draft`, { method: "POST", body: "{}" });
    await loadInboxData();
    renderSelectedEmail();
  });

  if (d) {
    const submitReview = async (action: string) => {
      const finalReply = el<HTMLTextAreaElement>("draft-reply-editor").value;
      const correctionReason = el<HTMLInputElement>("correction-reason").value;
      await apiFetch(`/api/inbox/emails/${encodeURIComponent(em.emailId)}/review`, {
        method: "POST",
        body: JSON.stringify({
          action,
          finalReply,
          correctionReason,
          reviewerName: "Support Lead",
          idempotencyKey: `ui-${em.emailId}-${Date.now()}`,
        }),
      });
      await loadInboxData();
      renderSelectedEmail();
    };
    el("rev-approve-btn").addEventListener("click", () => void submitReview("approve"));
    el("rev-edit-btn").addEventListener("click", () => void submitReview("edit_and_send"));
    el("rev-escalate-btn").addEventListener("click", () => void submitReview("escalate_expert"));
  }
}

el("inbox-filter").addEventListener("change", () => void loadInboxData());
el("new-email-toggle-btn").addEventListener("click", () => {
  const f = el("new-email-form");
  f.style.display = f.style.display === "none" ? "block" : "none";
});
el("ne-submit-btn").addEventListener("click", async () => {
  const senderName = el<HTMLInputElement>("ne-name").value.trim() || "Walk-in Client";
  const senderEmail = el<HTMLInputElement>("ne-email").value.trim() || "client@example.com";
  const subject = el<HTMLInputElement>("ne-subject").value.trim();
  const body = el<HTMLTextAreaElement>("ne-body").value.trim();
  if (!subject || !body) return alert("Please enter both subject and email body.");
  const created = await apiFetch("/api/inbox/emails", {
    method: "POST",
    body: JSON.stringify({ senderName, senderEmail, subject, body }),
  });
  el("new-email-form").style.display = "none";
  el<HTMLInputElement>("ne-subject").value = "";
  el<HTMLTextAreaElement>("ne-body").value = "";
  selectedEmailId = created.emailId;
  await loadInboxData();
  renderSelectedEmail();
});

// --- TAB 3: MEETING TO SCOPE ---
let sampleTranscripts: Json[] = [];
let cachedProjects: Json[] = [];
let selectedRevision: Json | null = null;

async function loadScopeData() {
  try {
    if (sampleTranscripts.length === 0) {
      sampleTranscripts = await apiFetch("/api/scope/transcripts/samples");
      const sel = el<HTMLSelectElement>("scope-sample-select");
      sampleTranscripts.forEach((s) => {
        const opt = document.createElement("option");
        opt.value = s.filename;
        opt.textContent = s.filename;
        sel.appendChild(opt);
      });
    }

    cachedProjects = await apiFetch("/api/scope/projects");
    const projSel = el<HTMLSelectElement>("scope-project-select");
    const prevVal = projSel.value;
    projSel.innerHTML = `<option value="">New Project</option>` +
      cachedProjects.map((p) => `<option value="${escapeHtml(p.project_id)}">${escapeHtml(p.project_name)} (${escapeHtml(p.project_id)})</option>`).join("");
    if (prevVal) projSel.value = prevVal;

    const listEl = el("scope-projects-list");
    if (cachedProjects.length === 0) {
      listEl.innerHTML = `<div class="muted">No projects yet. Load Meeting A above and click "Run 5-Agent Pipeline".</div>`;
      return;
    }
    listEl.innerHTML = cachedProjects
      .map((p) => {
        const revsHtml = (p.revisions || [])
          .map(
            (r: Json) => `
            <div class="item-card" data-rev-id="${escapeHtml(r.revision_id)}" style="margin-top:6px;">
              <span class="badge ${r.approval_status === "approved" ? "ok" : "warn"}">${escapeHtml(r.approval_status)}</span>
              <strong>v${r.version_number} (${escapeHtml(r.meeting_label)})</strong>
              ${r.diff_report ? `<span class="badge danger">Has Diff</span>` : ""}
              <div class="muted">Likely: ${r.estimation?.total_likely_hours}h · ${r.estimation?.currency} ${r.estimation?.estimated_cost_likely}</div>
            </div>`
          )
          .join("");
        return `
          <div class="status-strip">
            <strong>${escapeHtml(p.project_name)}</strong> (${escapeHtml(p.project_id)})
            ${p.approved_baseline_revision_id ? `<span class="badge ok">Baseline: ${escapeHtml(p.approved_baseline_revision_id)}</span>` : `<span class="badge warn">No Approved Baseline</span>`}
            ${revsHtml}
          </div>`;
      })
      .join("");

    listEl.querySelectorAll<HTMLElement>("[data-rev-id]").forEach((node) => {
      node.addEventListener("click", () => {
        const rid = node.dataset.revId!;
        for (const p of cachedProjects) {
          const found = (p.revisions || []).find((r: Json) => r.revision_id === rid);
          if (found) {
            selectedRevision = found;
            renderRevisionDetail();
            break;
          }
        }
      });
    });
  } catch (e: any) {
    el("scope-projects-list").innerHTML = `<span class="badge danger">Scope Service Unavailable</span> ${escapeHtml(e.message)}`;
  }
}

function renderRevisionDetail() {
  const out = el("scope-output");
  const r = selectedRevision;
  if (!r) return;

  const feasRows = (r.feasibility || [])
    .map(
      (f: Json) =>
        `<tr><td>${escapeHtml(f.req_id)}</td><td><span class="badge">${escapeHtml(f.classification)}</span></td><td>${escapeHtml(f.rationale)}</td></tr>`
    )
    .join("");

  const taskRows = (r.estimation?.tasks || [])
    .map(
      (t: Json) =>
        `<tr><td>${escapeHtml(t.deliverable_name)}</td><td>${escapeHtml(t.phase)}</td><td>${t.low_hours}h</td><td><strong>${t.likely_hours}h</strong></td><td>${t.high_hours}h</td></tr>`
    )
    .join("");

  const diffHtml = r.diff_report
    ? `<h3>Follow-up Diff vs. Approved Baseline (${escapeHtml(r.diff_report.baseline_revision_id)})</h3>
       <div class="status-strip">${escapeHtml(r.diff_report.summary_text)} (Hours delta: ${r.diff_report.hours_delta_likely}h)</div>
       <ul>${(r.diff_report.items || [])
         .map(
           (d: Json) =>
             `<li><span class="badge ${d.change_type === "out_of_scope" ? "danger" : "warn"}">${escapeHtml(d.change_type)}</span> <strong>${escapeHtml(d.req_id)}</strong>: ${escapeHtml(d.summary)}</li>`
         )
         .join("")}</ul>`
    : "";

  out.innerHTML = `
    <div class="card-header-row">
      <div>
        <span class="badge ${r.approval_status === "approved" ? "ok" : "warn"}">${escapeHtml(r.approval_status)}</span>
        <strong>${escapeHtml(r.meeting_label)} (v${r.version_number})</strong>
      </div>
      <div class="btn-group">
        ${r.approval_status !== "approved" ? `<button id="approve-rev-btn" class="success">Approve &amp; Set Baseline</button>` : ""}
        <button id="send-rev-btn" class="primary">Send to Client</button>
      </div>
    </div>
    <div id="scope-action-msg" class="muted" style="margin:6px 0;"></div>
    ${diffHtml}
    <h3>Task 1 Feasibility Checks</h3>
    <table><thead><tr><th>Req</th><th>Classification</th><th>Rationale</th></tr></thead><tbody>${feasRows}</tbody></table>
    <h3>Task Effort Estimates (Total: ${r.estimation?.total_low_hours}h – ${r.estimation?.total_high_hours}h, Likely ${r.estimation?.total_likely_hours}h / ${r.estimation?.currency} ${r.estimation?.estimated_cost_likely})</h3>
    <table><thead><tr><th>Deliverable</th><th>Phase</th><th>Low</th><th>Likely</th><th>High</th></tr></thead><tbody>${taskRows}</tbody></table>
    <h3>Client Proposal Preview</h3>
    <pre>${escapeHtml(r.proposal?.markdown_preview)}</pre>
  `;

  const approveBtn = document.getElementById("approve-rev-btn");
  if (approveBtn) {
    approveBtn.addEventListener("click", async () => {
      const updated = await apiFetch(`/api/scope/projects/${r.project_id}/revisions/${r.revision_id}/approve`, {
        method: "POST",
        body: JSON.stringify({ reviewer_name: "Lead Consultant", notes: "Approved via UI" }),
      });
      selectedRevision = updated;
      await loadScopeData();
      renderRevisionDetail();
    });
  }

  el("send-rev-btn").addEventListener("click", async () => {
    const msg = el("scope-action-msg");
    try {
      const updated = await apiFetch(`/api/scope/projects/${r.project_id}/revisions/${r.revision_id}/send`, {
        method: "POST",
        body: JSON.stringify({ recipient_email: "client@example.com" }),
      });
      selectedRevision = updated;
      msg.innerHTML = `<span class="badge ok">Sent to client@example.com</span>`;
    } catch (e: any) {
      msg.innerHTML = `<span class="badge danger">Blocked by Approval Gate</span> ${escapeHtml(e.message)}`;
    }
  });
}

el<HTMLSelectElement>("scope-sample-select").addEventListener("change", (ev) => {
  const fn = (ev.target as HTMLSelectElement).value;
  const sample = sampleTranscripts.find((s) => s.filename === fn);
  if (!sample) return;
  el<HTMLTextAreaElement>("scope-transcript").value = sample.content;
  if (fn.includes("meeting_a")) el<HTMLInputElement>("scope-meeting-label").value = "Meeting A";
  if (fn.includes("meeting_b")) el<HTMLInputElement>("scope-meeting-label").value = "Meeting B";
  if (fn.includes("meeting_c")) el<HTMLInputElement>("scope-meeting-label").value = "Meeting C Follow-Up";
});

el("scope-process-btn").addEventListener("click", async () => {
  const out = el("scope-output");
  out.innerHTML = "Running 5-agent pipeline and checking Task 1 feasibility...";
  try {
    const rev = await apiFetch("/api/scope/projects/process", {
      method: "POST",
      body: JSON.stringify({
        project_id: el<HTMLSelectElement>("scope-project-select").value || null,
        project_name: el<HTMLInputElement>("scope-project-name").value.trim() || "Client Project",
        meeting_label: el<HTMLInputElement>("scope-meeting-label").value.trim() || "Meeting",
        transcript_text: el<HTMLTextAreaElement>("scope-transcript").value,
        hourly_rate: Number(el<HTMLInputElement>("scope-rate").value || "100"),
      }),
    });
    selectedRevision = rev;
    await loadScopeData();
    renderRevisionDetail();
  } catch (e: any) {
    out.innerHTML = `<span class="badge danger">Error</span> ${escapeHtml(e.message)}`;
  }
});

// --- INIT ---
void refreshHealth();
void loadKbStatusAndEscalations();
void loadInboxData();
void loadScopeData();
setInterval(() => void refreshHealth(), 15000);
