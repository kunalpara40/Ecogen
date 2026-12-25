(() => {
  "use strict";

  const SESSION_KEY = "ecogen_session_id";
  const sessionId = localStorage.getItem(SESSION_KEY) || `sess_${Math.random().toString(36).slice(2, 10)}`;
  localStorage.setItem(SESSION_KEY, sessionId);

  const $ = (id) => document.getElementById(id);

  const PAGE_TITLES = {
    overview: "Overview",
    gateway: "AI Gateway",
    "carbon-map": "Carbon Intelligence",
    analytics: "Analytics",
    assessments: "Assessments",
    recommendations: "Recommendations",
    reports: "ESG Reports",
    settings: "Settings",
  };

  function fmtNum(val, decimals = 6, suffix = "") {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "Unavailable";
    return `${Number(val).toFixed(decimals)}${suffix}`;
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function getGlobalDateRange() {
    const mode = $("global-period")?.value || "all";
    if (mode === "all") return { start: "", end: "" };
    const days = Number(mode);
    const endDate = new Date();
    const startDate = new Date();
    startDate.setDate(endDate.getDate() - days);
    const fmt = (d) => d.toISOString().slice(0, 10);
    return { start: fmt(startDate), end: fmt(endDate) };
  }

  function buildQS(start, end) {
    const p = new URLSearchParams();
    if (start) p.set("start_date", start);
    if (end) p.set("end_date", end);
    const qs = p.toString();
    return qs ? `?${qs}` : "";
  }

  function statusTag(status) {
    if (status === "success") return `<span class="tag tag-ok">success</span>`;
    return `<span class="tag tag-err">${escapeHtml(status || "error")}</span>`;
  }

  // Navigation
  const navBtns = document.querySelectorAll(".nav-btn");
  const tabPanels = document.querySelectorAll(".tab-panel");

  function switchTab(target) {
    navBtns.forEach((b) => {
      const active = b.dataset.tab === target;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    tabPanels.forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
    $("topbar-page-title").textContent = PAGE_TITLES[target] || "Overview";

    if (target === "overview") loadOverview();
    if (target === "gateway") renderChatThread();
    if (target === "analytics") loadAnalytics();
    if (target === "assessments") loadAssessments();
    if (target === "recommendations") loadRecommendations();
    if (target === "reports") {
      loadReportPreview();
      loadMethodology();
      loadAssessments();
      loadTargetProgress();
    }
    if (target === "settings") loadSettings();
  }

  navBtns.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-goto]").forEach((el) => {
    el.addEventListener("click", () => switchTab(el.dataset.goto));
  });

  $("collapse-btn").addEventListener("click", () => {
    $("app-shell").classList.toggle("collapsed");
  });

  $("global-period").addEventListener("change", () => {
    const activeTab = document.querySelector(".nav-btn.active")?.dataset.tab || "overview";
    if (activeTab === "overview") loadOverview();
    if (activeTab === "analytics") loadAnalytics();
    if (activeTab === "recommendations") loadRecommendations();
    if (activeTab === "reports") loadReportPreview();
  });

  // Health Check
  async function loadHealth() {
    const pill = $("health-pill");
    const label = $("health-label");
    try {
      const resp = await fetch("/api/health");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      pill.classList.add("ok");
      pill.classList.remove("err");
      label.textContent =
        data.live_models_configured > 0
          ? `Live · ${data.live_models_configured} models`
          : data.demo_mode
          ? "Demo simulation"
          : "No models";
      $("mode-banner").hidden = !(data.demo_mode && data.live_models_configured === 0);
      return data;
    } catch {
      pill.classList.add("err");
      pill.classList.remove("ok");
      label.textContent = "Offline";
      return null;
    }
  }

  // Reusable Charts
  function renderModelBars(containerId, models) {
    const el = $(containerId);
    if (!models || !models.length) {
      el.innerHTML = `<div class="empty-text" style="text-align:center;padding:24px 0;">No model usage recorded in this period.</div>`;
      return;
    }
    const maxReq = Math.max(...models.map((m) => m.requests || 0), 1);
    el.innerHTML = models
      .map((m) => {
        const pct = Math.max(4, Math.round(((m.requests || 0) / maxReq) * 100));
        return `
        <div class="bar-row">
          <div title="${escapeHtml(m.model_id)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(m.model_id)}</div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          <div class="mono" style="text-align:right;font-size:12px;">${m.requests}</div>
        </div>`;
      })
      .join("");
  }

  function renderTrendSvg(containerId, trends) {
    const el = $(containerId);
    if (!trends || !trends.length) {
      el.innerHTML = `<div class="empty-text" style="text-align:center;padding:24px 0;">No daily trend data in this period.</div>`;
      return;
    }
    const w = 540;
    const h = 195;
    const padX = 48;
    const padY = 26;
    const maxC = Math.max(...trends.map((t) => Number(t.carbon_kg_co2e || 0)), 0.000001);
    const slotW = (w - padX - 16) / trends.length;
    const barW = Math.max(10, Math.min(36, slotW - 10));

    const bars = trends
      .map((t, i) => {
        const val = Number(t.carbon_kg_co2e || 0);
        const bh = Math.max(3, (val / maxC) * (h - padY * 2));
        const x = padX + i * slotW + (slotW - barW) / 2;
        const y = h - padY - bh;
        const label = String(t.date || "").slice(5);
        return `
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="#176B4D">
            <title>${escapeHtml(t.date)}: ${t.requests} reqs · ${val.toFixed(6)} kg CO₂e (estimated)</title>
          </rect>
          <text x="${(x + barW / 2).toFixed(1)}" y="${h - 7}" text-anchor="middle" font-size="10" fill="#6C7770">${escapeHtml(label)}</text>`;
      })
      .join("");

    el.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="195" role="img" aria-label="Daily estimated CO2e emissions trend">
        <line x1="${padX}" y1="${padY}" x2="${w - 12}" y2="${padY}" stroke="#E4E8E3" stroke-dasharray="3 3"/>
        <line x1="${padX}" y1="${h - padY}" x2="${w - 12}" y2="${h - padY}" stroke="#CFD6CE"/>
        <text x="2" y="${padY + 4}" font-size="10" fill="#6C7770">${maxC.toFixed(5)}</text>
        <text x="2" y="${h - padY + 3}" font-size="10" fill="#6C7770">0</text>
        ${bars}
      </svg>`;
  }

  // Real-data Recommendations Builder
  function computeRecommendations(summary, models, requests) {
    const recs = [];
    const total = summary.total_requests || 0;
    if (total === 0) return recs;

    // 1. Repeated prompt caching opportunity (based on privacy-safe prompt_ref hashes)
    const refCounts = {};
    requests.forEach((r) => {
      if (r.prompt_ref) refCounts[r.prompt_ref] = (refCounts[r.prompt_ref] || 0) + 1;
    });
    const dupRequests = Object.values(refCounts).reduce((acc, c) => acc + (c > 1 ? c - 1 : 0), 0);
    if (dupRequests > 0) {
      const pct = ((dupRequests / Math.max(requests.length, 1)) * 100).toFixed(1);
      recs.push({
        title: "Enable Response Caching for Repeated Prompts",
        desc: `${dupRequests} of ${requests.length} recent request(s) (${pct}%) match an earlier prompt reference. Caching eliminates redundant inference energy, latency, and API cost.`,
        priority: dupRequests >= 3 ? "High" : "Medium",
        effort: "Low",
        impact: `Up to ~${pct}% reduction on repeated traffic`,
      });
    }

    // 2. Heavy model usage on low-complexity tasks
    const heavyLow = requests.filter(
      (r) => r.complexity === "low" && (String(r.selected_model).includes("large") || String(r.selected_model).includes("pro"))
    );
    if (heavyLow.length > 0) {
      recs.push({
        title: "Route Low-Complexity Tasks to Compact Models",
        desc: `${heavyLow.length} low-complexity request(s) used a large/pro tier model. Review quality thresholds or enable Eco-First routing for classification and simple Q&A.`,
        priority: "High",
        effort: "Low",
        impact: "Lower estimated kWh & CO₂e per request",
      });
    }

    // 3. Failure / retry overhead
    const failed = summary.failed_requests || 0;
    if (failed > 0) {
      recs.push({
        title: "Reduce Provider Failure & Retry Waste",
        desc: `${failed} request(s) failed during the reporting window. Verify API keys, quotas, and model availability to prevent wasted compute and failover latency.`,
        priority: "Medium",
        effort: "Medium",
        impact: "Improved reliability & lower retry overhead",
      });
    }

    // 4. Positive baseline savings insight
    if (summary.carbon_saved_pct != null && summary.carbon_saved_pct > 0) {
      recs.push({
        title: "Maintain Quality-Constrained Routing Policy",
        desc: `Current routing saves an estimated ${summary.carbon_saved_pct.toFixed(1)}% CO₂e (${fmtNum(summary.carbon_saved_kg_co2e, 6, " kg")}) compared with routing all requests to ${summary.baseline_model}.`,
        priority: "Low",
        effort: "Low",
        impact: `${fmtNum(summary.energy_saved_kwh, 6, " kWh")} estimated energy avoided`,
      });
    }

    // 5. Demo / simulated provenance reminder
    if ((summary.simulated_requests || 0) > 0) {
      recs.push({
        title: "Switch Simulated Records to Live Provider Telemetry",
        desc: `${summary.simulated_requests} of ${total} record(s) used Demo Simulation Mode. Configure live keys in .env before using outputs for internal ESG review.`,
        priority: "Medium",
        effort: "Low",
        impact: "Higher audit & reporting confidence",
      });
    }

    // 6. Grid carbon factor upgrade
    recs.push({
      title: "Configure Region-Aware Grid Carbon Intensity",
      desc: "Add ELECTRICITY_MAPS_API_KEY in .env to evaluate workloads against live regional grid factors in Carbon Intelligence instead of a static global average.",
      priority: "Low",
      effort: "Low",
      impact: "More accurate scenario modeling",
    });

    return recs;
  }

  function priorityTag(priority) {
    if (priority === "High") return `<span class="tag tag-err">High priority</span>`;
    if (priority === "Medium") return `<span class="tag tag-warn">Medium</span>`;
    return `<span class="tag tag-neutral">Low</span>`;
  }

  function gradeClass(grade) {
    const g = String(grade || "").toLowerCase();
    if (g === "a") return "grade-a";
    if (g === "b") return "grade-b";
    if (g === "c") return "grade-c";
    if (g === "d") return "grade-d";
    if (g === "f") return "grade-f";
    return "";
  }

  async function loadHealthCheck(qs) {
    const gradeEl = $("hc-overall-grade");
    const scoreEl = $("hc-overall-score");
    const grid = $("hc-pillars-grid");
    const noteEl = $("hc-note");
    if (!grid) return;

    try {
      const resp = await fetch(`/api/analytics/health-check${qs}`);
      if (!resp.ok) throw new Error("Health check unavailable");
      const data = await resp.json();

      gradeEl.textContent = data.overall_grade || "N/A";
      gradeEl.className = `grade-badge ${gradeClass(data.overall_grade)}`;
      scoreEl.textContent = data.overall_score != null ? `${data.overall_score} / 100` : "No data yet";
      noteEl.textContent = data.methodology_note || "";

      const pillars = Object.values(data.pillars || {});
      grid.innerHTML = pillars
        .map((p) => {
          const pct = p.score != null ? Math.max(2, Math.min(100, Number(p.score))) : 0;
          const gc = gradeClass(p.grade);
          return `
          <div class="hc-card">
            <div class="hc-top">
              <span class="hc-label">${escapeHtml(p.label)}</span>
              <span class="grade-badge ${gc}" style="min-width:28px;height:24px;font-size:12px;">${escapeHtml(p.grade)}</span>
            </div>
            <div class="hc-score-row">
              <strong>${p.score != null ? `${p.score} / 100` : "—"}</strong>
              <span>${escapeHtml(p.metric_value || p.status)}</span>
            </div>
            <div class="hc-bar-track"><div class="hc-bar-fill ${gc}" style="width:${pct}%"></div></div>
            <p class="hc-desc">${escapeHtml(p.summary)}</p>
          </div>`;
        })
        .join("");
    } catch {
      grid.innerHTML = `<div class="empty-text">Unable to load sustainability health check.</div>`;
    }
  }

  // 1. OVERVIEW
  async function loadOverview() {
    const { start, end } = getGlobalDateRange();
    const qs = buildQS(start, end);
    loadHealthCheck(qs);
    try {
      const [sumResp, modResp, reqResp] = await Promise.all([
        fetch(`/api/analytics/summary${qs}`),
        fetch(`/api/analytics/models${qs}`),
        fetch(`/api/requests${qs}${qs ? "&" : "?"}limit=10`),
      ]);
      const sum = await sumResp.json();
      const modData = await modResp.json();
      const reqData = await reqResp.json();
      const reqs = reqData.records || [];

      $("ov-kpi-requests").textContent = String(sum.total_requests || 0);
      $("ov-kpi-req-split").textContent = `${sum.successful_requests || 0} succeeded · ${sum.failed_requests || 0} failed`;
      $("ov-kpi-energy").textContent = fmtNum(sum.total_energy_kwh, 6, " kWh");
      $("ov-kpi-carbon").textContent = fmtNum(sum.total_carbon_kg_co2e, 6, " kg");
      $("ov-kpi-baseline").textContent = `Baseline: ${sum.baseline_model || "—"}`;
      $("ov-kpi-saved").textContent = fmtNum(sum.carbon_saved_kg_co2e, 6, " kg");
      $("ov-kpi-saved-pct").textContent =
        sum.carbon_saved_pct != null ? `${sum.carbon_saved_pct.toFixed(1)}% estimated reduction` : "No baseline comparison yet";

      renderTrendSvg("ov-trend-chart", sum.trends || []);
      renderModelBars("ov-model-chart", modData.models || []);

      const tbody = $("ov-recent-tbody");
      if (!reqs.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No requests recorded yet. Run a prompt in AI Gateway to populate telemetry.</td></tr>`;
      } else {
        tbody.innerHTML = reqs
          .slice(0, 8)
          .map(
            (r) => `
          <tr>
            <td><span class="mono">${escapeHtml(String(r.request_id).slice(0, 12))}</span></td>
            <td>${escapeHtml(r.task_category)} <span class="mono-muted">(${escapeHtml(r.complexity)})</span></td>
            <td>${escapeHtml(r.selected_model)}</td>
            <td>${statusTag(r.status)}</td>
            <td class="num">${fmtNum(r.latency_ms, 0, " ms")}</td>
            <td class="num">${fmtNum(r.carbon_kg_co2e, 6)}</td>
            <td><span class="tag tag-est">${escapeHtml(r.data_quality)}</span></td>
          </tr>`
          )
          .join("");
      }

      const qList = $("ov-quality-list");
      const dq = sum.data_quality_breakdown || [];
      if (!dq.length) {
        qList.innerHTML = `<div class="empty-text">No data-quality records available.</div>`;
      } else {
        qList.innerHTML = dq
          .map(
            (item) => `
          <div class="list-item">
            <span>${escapeHtml(item.data_quality)}</span>
            <strong class="mono">${item.count}</strong>
          </div>`
          )
          .join("");
      }

      const recs = computeRecommendations(sum, modData.models || [], reqs);
      const recPrev = $("ov-recs-preview");
      if (!recs.length) {
        recPrev.innerHTML = `<div class="empty-text">Recommendations appear once requests are recorded.</div>`;
      } else {
        recPrev.innerHTML = recs
          .slice(0, 3)
          .map(
            (r) => `
          <div class="list-item" style="align-items:flex-start;flex-direction:column;gap:4px;">
            <div style="display:flex;justify-content:space-between;width:100%;align-items:center;gap:6px;">
              <strong style="font-size:12px;">${escapeHtml(r.title)}</strong>
              ${priorityTag(r.priority)}
            </div>
            <span class="mono-muted">${escapeHtml(r.impact)}</span>
          </div>`
          )
          .join("");
      }
    } catch {
      $("ov-recent-tbody").innerHTML = `<tr><td colspan="7" class="empty-cell">Unable to load dashboard data.</td></tr>`;
    }
  }

  $("ov-refresh-btn").addEventListener("click", loadOverview);

  // 2. AI GATEWAY (ChatGPT-Style Conversation)
  const HISTORY_KEY = "ecogen_chat_history";
  let chatHistory = [];
  try {
    chatHistory = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
  } catch {
    chatHistory = [];
  }
  let stageTimer = null;
  let typingTimer = null;

  function stopChatTimers() {
    if (stageTimer) {
      clearInterval(stageTimer);
      stageTimer = null;
    }
    if (typingTimer) {
      clearInterval(typingTimer);
      typingTimer = null;
    }
  }

  function openInspector(show) {
    const drawer = $("gw-inspector");
    if (drawer) drawer.hidden = !show;
  }

  $("gw-inspector-toggle")?.addEventListener("click", () => {
    openInspector($("gw-inspector").hidden);
  });
  $("gw-inspector-close")?.addEventListener("click", () => openInspector(false));

  // Auto-resize ChatGPT textarea & submit on Enter (Shift+Enter for newline)
  const promptInput = $("prompt-input");
  promptInput.addEventListener("input", () => {
    promptInput.style.height = "auto";
    promptInput.style.height = `${Math.min(promptInput.scrollHeight, 160)}px`;
  });
  promptInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      $("gateway-form").requestSubmit();
    }
  });

  $("gw-clear-btn").addEventListener("click", () => {
    stopChatTimers();
    chatHistory = [];
    localStorage.removeItem(HISTORY_KEY);
    $("gw-error").textContent = "";
    renderChatThread();
  });

  function renderChatThread() {
    const thread = $("gw-thread");
    if (!thread) return;

    if (!chatHistory.length) {
      thread.innerHTML = `
        <div class="cg-empty">
          <h2>How can I help today?</h2>
          <p>Prompts are automatically routed to the lowest-impact model that meets your quality policy.</p>
          <div class="cg-suggestions">
            <button type="button" class="cg-suggest-btn" data-prompt="Explain photosynthesis in simple terms">
              Explain photosynthesis in simple terms
              <span class="cg-suggest-sub">Low complexity · lightweight model</span>
            </button>
            <button type="button" class="cg-suggest-btn" data-prompt="Summarize key ESG reporting best practices for enterprise AI workloads.">
              Summarize ESG reporting best practices
              <span class="cg-suggest-sub">Summarization · balanced tier</span>
            </button>
            <button type="button" class="cg-suggest-btn" data-prompt="Write a Python function to validate CSV rows and handle missing values cleanly.">
              Write a Python CSV validator
              <span class="cg-suggest-sub">Code generation · higher threshold</span>
            </button>
            <button type="button" class="cg-suggest-btn" data-prompt="Design a scalable distributed architecture and analyze trade-offs between latency, cost, and carbon footprint step-by-step.">
              Distributed architecture trade-offs
              <span class="cg-suggest-sub">Complex reasoning · flagship tier</span>
            </button>
          </div>
        </div>`;
      thread.querySelectorAll(".cg-suggest-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          promptInput.value = btn.dataset.prompt;
          $("gateway-form").requestSubmit();
        });
      });
      return;
    }

    thread.innerHTML = chatHistory
      .map((item, idx) => {
        if (item.role === "user") {
          return `<div class="cg-msg user"><div class="cg-user-bubble">${escapeHtml(item.text)}</div></div>`;
        }
        const m = item.metrics || {};
        return `
        <div class="cg-msg assistant">
          <div class="cg-assistant-body">${escapeHtml(item.text)}</div>
          <div class="cg-assistant-meta">
            <span class="tag tag-ok">${escapeHtml(item.selected_model)}</span>
            <span class="tag tag-est">Est. ${fmtNum(m.carbon_kg_co2e, 6, " kg CO₂e")}</span>
            <span>${fmtNum(m.latency_ms, 0, " ms")}</span>
            ${item.fallback_used ? `<span class="tag tag-warn">Failover</span>` : ""}
            <button type="button" class="link-btn cg-inspect-btn" data-idx="${idx}">Inspect routing</button>
          </div>
        </div>`;
      })
      .join("");

    thread.querySelectorAll(".cg-inspect-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const entry = chatHistory[Number(btn.dataset.idx)];
        if (entry && entry.fullData) {
          renderInspector(entry.fullData);
          openInspector(true);
        }
      });
    });

    thread.scrollTop = thread.scrollHeight;
  }

  function appendThinkingIndicator() {
    const thread = $("gw-thread");
    const row = document.createElement("div");
    row.className = "cg-msg assistant";
    row.id = "cg-thinking-row";
    row.innerHTML = `
      <div class="cg-thinking">
        <span class="cg-dots" aria-hidden="true"><span></span><span></span><span></span></span>
        <span id="cg-thinking-text">Analyzing task complexity...</span>
      </div>`;
    thread.appendChild(row);
    thread.scrollTop = thread.scrollHeight;

    const stages = [
      "Analyzing task complexity...",
      "Selecting lowest-impact eligible model...",
      "Generating response...",
    ];
    let i = 0;
    stageTimer = setInterval(() => {
      i = (i + 1) % stages.length;
      const el = $("cg-thinking-text");
      if (el) el.textContent = stages[i];
    }, 1100);
  }

  function streamAssistantReply(data, historyIdx) {
    const thread = $("gw-thread");
    const fullText = data.answer || "(Empty response)";
    const m = data.metrics || {};

    const msg = document.createElement("div");
    msg.className = "cg-msg assistant";
    const body = document.createElement("div");
    body.className = "cg-assistant-body";
    const cursor = document.createElement("span");
    cursor.className = "cg-cursor";
    body.appendChild(cursor);

    const meta = document.createElement("div");
    meta.className = "cg-assistant-meta";
    meta.style.opacity = "0";
    meta.style.transition = "opacity 0.25s ease";
    meta.innerHTML = `
      <span class="tag tag-ok">${escapeHtml(data.selected_model)}</span>
      <span class="tag tag-est">Est. ${fmtNum(m.carbon_kg_co2e, 6, " kg CO₂e")}</span>
      <span>${fmtNum(m.latency_ms, 0, " ms")}</span>
      ${data.fallback_used ? `<span class="tag tag-warn">Failover</span>` : ""}
      <button type="button" class="link-btn cg-inspect-btn" data-idx="${historyIdx}">Inspect routing</button>`;

    msg.appendChild(body);
    msg.appendChild(meta);
    thread.appendChild(msg);
    thread.scrollTop = thread.scrollHeight;

    const tokens = fullText.match(/\S+\s*|\n+/g) || [fullText];
    const step = Math.max(1, Math.ceil(tokens.length / 80));
    let pos = 0;

    typingTimer = setInterval(() => {
      pos = Math.min(tokens.length, pos + step);
      body.textContent = tokens.slice(0, pos).join("");
      body.appendChild(cursor);
      thread.scrollTop = thread.scrollHeight;

      if (pos >= tokens.length) {
        clearInterval(typingTimer);
        typingTimer = null;
        cursor.remove();
        meta.style.opacity = "1";
        meta.querySelector(".cg-inspect-btn")?.addEventListener("click", () => {
          renderInspector(data);
          openInspector(true);
        });
      }
    }, 22);
  }

  function renderInspector(data) {
    $("inspector-empty").hidden = true;
    $("inspector-body").hidden = false;
    const m = data.metrics || {};
    $("insp-req-id").textContent = data.request_id || "—";
    $("insp-policy-tag").textContent = data.routing_policy || "balanced";
    $("insp-model").textContent = data.selected_model_display || data.selected_model || "—";
    $("insp-tier").textContent = `${data.provider} · ${data.energy_tier}`;
    $("insp-task").textContent = `${data.task_category} · ${data.complexity}`;
    $("insp-overhead").textContent = fmtNum(data.router_overhead_ms, 2, " ms");
    $("insp-reason").textContent = data.routing_reason || "";
    $("insp-tokens").textContent =
      m.input_tokens != null && m.output_tokens != null ? `${m.input_tokens} / ${m.output_tokens}` : "Unavailable";
    $("insp-token-src").textContent = m.token_source || "unavailable";
    $("insp-latency").textContent = fmtNum(m.latency_ms, 1, " ms");
    $("insp-energy").textContent = fmtNum(m.energy_kwh, 6, " kWh");
    $("insp-carbon").textContent = fmtNum(m.carbon_kg_co2e, 6, " kg");
    $("insp-water").textContent = fmtNum(m.water_liters, 4, " L");
    $("insp-water-src").textContent = m.water_liters != null ? "estimated" : "unavailable";
    $("insp-saved").textContent =
      m.carbon_saved_kg_co2e != null ? fmtNum(m.carbon_saved_kg_co2e, 6, " kg") : "Unavailable";
    $("insp-baseline-src").textContent = `vs ${m.baseline_model || "baseline"}`;

    $("insp-region-note").textContent = m.execution_region
      ? `Region: ${m.execution_region} (${m.carbon_intensity_gco2_kwh ?? "—"} gCO₂e/kWh) · Label: ${m.region_label_type} (estimation scenario, not verified physical host).`
      : `Region: Global Default (${m.carbon_intensity_gco2_kwh ?? "—"} gCO₂e/kWh) · Label: ${m.region_label_type || "global_default"}.`;

    const cands = data.candidates || [];
    const cBody = $("insp-candidates");
    if (!cands.length) {
      cBody.innerHTML = `<tr><td colspan="4" class="empty-cell">No candidate evaluation data.</td></tr>`;
    } else {
      cBody.innerHTML = cands
        .map(
          (c) => `
        <tr class="${c.model_id === data.selected_model ? "selected-row" : ""}">
          <td>${escapeHtml(c.model_id)}</td>
          <td class="num">${escapeHtml(c.capability_score)}</td>
          <td>${c.meets_threshold ? `<span class="tag tag-ok">Pass</span>` : `<span class="tag tag-neutral">Below</span>`}</td>
          <td class="num">${fmtNum(c.estimated_carbon_kg_co2e, 6)}</td>
        </tr>`
        )
        .join("");
    }
  }

  $("gateway-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const prompt = promptInput.value.trim();
    const errEl = $("gw-error");
    const submitBtn = $("gw-submit-btn");
    errEl.textContent = "";
    if (!prompt) return;

    stopChatTimers();
    submitBtn.disabled = true;

    chatHistory.push({ role: "user", text: prompt });
    renderChatThread();
    appendThinkingIndicator();
    promptInput.value = "";
    promptInput.style.height = "auto";

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          session_id: sessionId,
          policy: $("policy-select").value,
          execution_region: $("region-select")?.value || null,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        const msg =
          typeof data.detail === "string"
            ? data.detail
            : data.detail?.message || `Request failed (HTTP ${resp.status}).`;
        throw new Error(msg);
      }
      stopChatTimers();
      $("cg-thinking-row")?.remove();
      const entry = {
        role: "assistant",
        text: data.answer || "(Empty response)",
        selected_model: data.selected_model,
        fallback_used: data.fallback_used,
        metrics: data.metrics,
        fullData: data,
      };
      chatHistory.push(entry);
      localStorage.setItem(HISTORY_KEY, JSON.stringify(chatHistory.slice(-40)));
      renderInspector(data);
      streamAssistantReply(data, chatHistory.length - 1);
    } catch (err) {
      stopChatTimers();
      $("cg-thinking-row")?.remove();
      errEl.textContent = err.message || "Unable to complete request.";
      chatHistory.pop();
      renderChatThread();
      promptInput.value = prompt;
    } finally {
      submitBtn.disabled = false;
    }
  });

  // 3. ANALYTICS
  async function loadAnalytics() {
    const start = $("an-start").value || getGlobalDateRange().start;
    const end = $("an-end").value || getGlobalDateRange().end;
    const qs = buildQS(start, end);
    try {
      const [sumResp, modResp, reqResp] = await Promise.all([
        fetch(`/api/analytics/summary${qs}`),
        fetch(`/api/analytics/models${qs}`),
        fetch(`/api/requests${qs}${qs ? "&" : "?"}limit=100`),
      ]);
      const sum = await sumResp.json();
      const modData = await modResp.json();
      const reqData = await reqResp.json();

      $("an-latency").textContent = fmtNum(sum.avg_latency_ms, 0, " ms");
      $("an-overhead").textContent = fmtNum(sum.avg_router_overhead_ms, 2, " ms");
      $("an-water").textContent = fmtNum(sum.total_water_liters, 4, " L");
      $("an-water-note").textContent = sum.total_water_liters != null ? "estimated (WUE factor)" : "unavailable";
      $("an-fallbacks").textContent = String(sum.fallback_requests || 0);

      const mBody = $("an-models-tbody");
      const models = modData.models || [];
      if (!models.length) {
        mBody.innerHTML = `<tr><td colspan="9" class="empty-cell">No model records available.</td></tr>`;
      } else {
        mBody.innerHTML = models
          .map(
            (m) => `
          <tr>
            <td><strong>${escapeHtml(m.model_id)}</strong></td>
            <td>${escapeHtml(m.provider)}</td>
            <td class="num">${m.requests}</td>
            <td class="num">${Number(m.success_rate_pct || 0).toFixed(1)}%</td>
            <td class="num">${m.input_tokens} / ${m.output_tokens}</td>
            <td class="num">${fmtNum(m.avg_latency_ms, 0, " ms")}</td>
            <td class="num">${fmtNum(m.total_energy_kwh, 6)}</td>
            <td class="num">${fmtNum(m.total_carbon_kg_co2e, 6)}</td>
            <td class="num">${fmtNum(m.total_water_liters, 4)}</td>
          </tr>`
          )
          .join("");
      }

      const rBody = $("an-requests-tbody");
      const rows = reqData.records || [];
      if (!rows.length) {
        rBody.innerHTML = `<tr><td colspan="10" class="empty-cell">No audit records found.</td></tr>`;
      } else {
        rBody.innerHTML = rows
          .map(
            (r) => `
          <tr>
            <td><span class="mono">${escapeHtml(String(r.request_id).slice(0, 12))}</span></td>
            <td class="mono">${escapeHtml(String(r.timestamp).replace("T", " ").slice(0, 19))}</td>
            <td>${escapeHtml(r.task_category)} / ${escapeHtml(r.complexity)}</td>
            <td>${escapeHtml(r.selected_model)}</td>
            <td>${escapeHtml(r.provider)}</td>
            <td>${escapeHtml(r.execution_region || "global")}</td>
            <td>${statusTag(r.status)}</td>
            <td class="num">${fmtNum(r.latency_ms, 0, " ms")}</td>
            <td class="num">${fmtNum(r.carbon_kg_co2e, 6)}</td>
            <td>${escapeHtml(r.data_quality)}</td>
          </tr>`
          )
          .join("");
      }
    } catch {
      $("an-models-tbody").innerHTML = `<tr><td colspan="9" class="empty-cell">Failed to load analytics.</td></tr>`;
    }
  }

  $("an-apply-btn").addEventListener("click", loadAnalytics);
  $("an-reset-btn").addEventListener("click", () => {
    $("an-start").value = "";
    $("an-end").value = "";
    loadAnalytics();
  });

  // 4. RECOMMENDATIONS
  async function loadRecommendations() {
    const { start, end } = getGlobalDateRange();
    const qs = buildQS(start, end);
    const wrap = $("recommendations-list");
    try {
      const [sumResp, modResp, reqResp] = await Promise.all([
        fetch(`/api/analytics/summary${qs}`),
        fetch(`/api/analytics/models${qs}`),
        fetch(`/api/requests${qs}${qs ? "&" : "?"}limit=200`),
      ]);
      const sum = await sumResp.json();
      const modData = await modResp.json();
      const reqData = await reqResp.json();

      const recs = computeRecommendations(sum, modData.models || [], reqData.records || []);
      if (!recs.length) {
        wrap.innerHTML = `
          <div class="panel empty-state-panel">
            <h3>No recommendations yet</h3>
            <p class="muted">Execute requests through AI Gateway to generate recommendations from actual routing and sustainability data.</p>
          </div>`;
        return;
      }

      wrap.innerHTML = recs
        .map(
          (r) => `
        <article class="rec-card">
          <div class="rec-card-top">
            <div class="rec-title">${escapeHtml(r.title)}</div>
            ${priorityTag(r.priority)}
          </div>
          <p class="rec-desc">${escapeHtml(r.desc)}</p>
          <div class="rec-meta">
            <span>Effort: <strong>${escapeHtml(r.effort)}</strong></span>
            <span>Impact: <strong>${escapeHtml(r.impact)}</strong></span>
          </div>
        </article>`
        )
        .join("");
    } catch {
      wrap.innerHTML = `<div class="panel empty-state-panel"><p class="muted">Unable to evaluate recommendations.</p></div>`;
    }
  }

  $("rec-refresh-btn").addEventListener("click", loadRecommendations);

  // 5. ESG REPORTS
  async function loadReportPreview() {
    const start = $("rep-start").value || getGlobalDateRange().start;
    const end = $("rep-end").value || getGlobalDateRange().end;
    const qs = buildQS(start, end);
    try {
      const [sumResp, modResp] = await Promise.all([
        fetch(`/api/analytics/summary${qs}`),
        fetch(`/api/analytics/models${qs}`),
      ]);
      const s = await sumResp.json();
      const modData = await modResp.json();

      $("rep-total-req").textContent = String(s.total_requests || 0);
      $("rep-ok-fail").textContent = `${s.successful_requests || 0} / ${s.failed_requests || 0}`;
      $("rep-energy").textContent = fmtNum(s.total_energy_kwh, 6, " kWh");
      $("rep-carbon").textContent = fmtNum(s.total_carbon_kg_co2e, 6, " kg");
      $("rep-water").textContent = fmtNum(s.total_water_liters, 4, " L");
      $("rep-saved").textContent =
        s.carbon_saved_kg_co2e != null
          ? `${fmtNum(s.carbon_saved_kg_co2e, 6, " kg")} (${s.carbon_saved_pct ?? 0}%)`
          : "Unavailable";

      const mBody = $("rep-models-tbody");
      const models = modData.models || [];
      if (!models.length) {
        mBody.innerHTML = `<tr><td colspan="6" class="empty-cell">No records in selected period.</td></tr>`;
      } else {
        mBody.innerHTML = models
          .map(
            (m) => `
          <tr>
            <td><strong>${escapeHtml(m.model_id)}</strong></td>
            <td>${escapeHtml(m.provider)}</td>
            <td class="num">${m.requests}</td>
            <td class="num">${fmtNum(m.total_energy_kwh, 6)}</td>
            <td class="num">${fmtNum(m.total_carbon_kg_co2e, 6)}</td>
            <td class="num">${fmtNum(m.total_water_liters, 4)}</td>
          </tr>`
          )
          .join("");
      }
    } catch {
      $("rep-total-req").textContent = "Error";
    }
  }

  async function loadMethodology() {
    try {
      const resp = await fetch("/api/methodology");
      const m = await resp.json();
      $("meth-version").textContent = m.methodology_version || "v1.0.0";
      $("rep-disclaimer").textContent = m.disclaimer || "";
      const p = m.parameters || {};
      const sources = m.factor_sources || {};
      const sourceItems = Object.entries(sources)
        .map(
          ([key, s]) =>
            `<li><strong>${escapeHtml(key)}</strong> <span class="tag ${
              s.status === "assumption" ? "tag-warn" : "tag-est"
            }">${escapeHtml(s.status)}</span> — ${escapeHtml(s.published_reference)} <em>(${escapeHtml(
              s.configured_value_note
            )})</em></li>`
        )
        .join("");
      const verifyItems = (m.assumptions_to_verify || [])
        .map((a) => `<li>${escapeHtml(a)}</li>`)
        .join("");

      $("methodology-content").innerHTML = `
        <p><strong>Calculation Method:</strong> <code>${escapeHtml(m.calculation_method)}</code></p>
        <p><strong>Formulas:</strong><br/>
          Energy: <code>${escapeHtml(m.formulas.energy_kwh)}</code><br/>
          Carbon: <code>${escapeHtml(m.formulas.carbon_kg_co2e)}</code><br/>
          Water: <code>${escapeHtml(m.formulas.water_liters)}</code>
        </p>
        <p><strong>Configured Factors:</strong></p>
        <ul>
          <li>Data-center PUE: <strong>${escapeHtml(p.datacenter_pue)}</strong> <span class="tag tag-warn">assumption</span></li>
          <li>Global Grid Carbon Intensity: <strong>${escapeHtml(p.grid_carbon_intensity_kg_per_kwh)} kg CO₂e/kWh</strong> — ${escapeHtml(p.grid_carbon_intensity_source)}</li>
          <li>Water Factor: <strong>${p.water_liters_per_kwh != null ? `${p.water_liters_per_kwh} L/kWh` : "Disabled (unavailable)"}</strong> — ${escapeHtml(p.water_estimate_source)}</li>
          <li>Baseline Comparator Model: <strong>${escapeHtml(p.baseline_model_id)}</strong></li>
        </ul>
        <p><strong>Published Sources &amp; Factor Status:</strong></p>
        <ul>${sourceItems}</ul>
        <p><strong>Assumptions Requiring Verification:</strong></p>
        <ul>${verifyItems}</ul>
        <p><strong>Known Limitations:</strong></p>
        <ul>${(m.limitations || []).map((l) => `<li>${escapeHtml(l)}</li>`).join("")}</ul>`;
    } catch {
      $("methodology-content").innerHTML = `<p class="empty-text">Unable to load methodology metadata.</p>`;
    }
  }

  function triggerDownload(format) {
    const start = $("rep-start").value || getGlobalDateRange().start;
    const end = $("rep-end").value || getGlobalDateRange().end;
    const p = new URLSearchParams();
    if (start) p.set("start_date", start);
    if (end) p.set("end_date", end);
    p.set("format", format);
    window.location.href = `/api/reports/esg?${p.toString()}`;
  }

  $("download-pdf-btn").addEventListener("click", () => triggerDownload("pdf"));
  $("download-csv-btn").addEventListener("click", () => triggerDownload("csv"));
  $("rep-preview-btn").addEventListener("click", loadReportPreview);

  // 5b. CO2 TARGETS, ASSESSMENTS & CSV IMPORT
  async function loadTargetProgress() {
    const tag = $("target-status-tag");
    const box = $("target-progress-box");
    if (!tag || !box) return;
    try {
      const resp = await fetch("/api/targets");
      if (!resp.ok) return;
      const t = await resp.json();
      if (!t.configured) {
        tag.textContent = "Not set";
        tag.className = "tag tag-neutral";
        box.hidden = true;
        return;
      }
      $("target-pct-input").value = t.target_reduction_pct;
      if (t.note) $("target-note-input").value = t.note;
      tag.textContent = t.status === "on_track" ? "On track" : t.status;
      tag.className = `tag ${t.status === "on_track" ? "tag-ok" : "tag-warn"}`;
      box.hidden = false;
      box.textContent = `Target: ${t.target_reduction_pct}% CO₂e reduction vs baseline model · Achieved (est.): ${
        t.achieved_reduction_pct != null ? `${t.achieved_reduction_pct}%` : "No data yet"
      } · Progress: ${t.progress_pct != null ? `${t.progress_pct}%` : "—"}.`;
    } catch {
      tag.textContent = "Unavailable";
    }
  }

  $("target-save-btn")?.addEventListener("click", async () => {
    const pct = Number($("target-pct-input").value);
    const note = $("target-note-input").value.trim();
    const resp = await fetch("/api/targets", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_reduction_pct: pct, note: note || null }),
    });
    if (resp.ok) loadTargetProgress();
  });

  async function loadAssessments() {
    const tbody = $("asmt-tbody");
    if (!tbody) return;
    try {
      const resp = await fetch("/api/assessments");
      if (!resp.ok) throw new Error("auth");
      const data = await resp.json();
      const items = data.assessments || [];
      const cmpA = $("asmt-cmp-a");
      const cmpB = $("asmt-cmp-b");
      if (cmpA && cmpB) {
        const opts = items
          .map((a) => `<option value="${escapeHtml(a.assessment_id)}">${escapeHtml(a.app_name)} (${escapeHtml(a.model_size)})</option>`)
          .join("");
        cmpA.innerHTML = `<option value="">Select assessment...</option>${opts}`;
        cmpB.innerHTML = `<option value="">Select assessment...</option>${opts}`;
        if (items.length >= 2) {
          cmpA.value = items[0].assessment_id;
          cmpB.value = items[1].assessment_id;
        }
      }
      if (!items.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No saved assessments yet.</td></tr>`;
        return;
      }
      tbody.innerHTML = items
        .map((a) => {
          const strats = a.strategies || [];
          const top = strats.length
            ? strats.reduce((best, s) =>
                (s.estimated_yearly_co2e_saved_kg || 0) > (best.estimated_yearly_co2e_saved_kg || 0) ? s : best
              )
            : null;
          return `
          <tr>
            <td><strong>${escapeHtml(a.app_name)}</strong></td>
            <td>${escapeHtml(a.model_size)}</td>
            <td class="num">${Number(a.requests_per_day).toLocaleString()}</td>
            <td class="num">${fmtNum(a.monthly_co2e_kg, 2)}</td>
            <td class="num">${fmtNum(a.yearly_co2e_kg, 2)}</td>
            <td class="num">${a.yearly_cost_usd != null ? fmtNum(a.yearly_cost_usd, 2) : "—"}</td>
            <td>${top ? `${escapeHtml(top.title)} (~${top.estimated_yearly_co2e_saved_kg} kg/yr saved)` : "—"}</td>
          </tr>`;
        })
        .join("");
    } catch {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">Sign in to view assessments.</td></tr>`;
    }
  }

  $("asmt-cmp-btn")?.addEventListener("click", async () => {
    const idA = $("asmt-cmp-a")?.value;
    const idB = $("asmt-cmp-b")?.value;
    const box = $("asmt-cmp-result");
    if (!box) return;
    if (!idA || !idB || idA === idB) {
      box.hidden = false;
      box.textContent = "Please select two distinct saved assessments to compare.";
      return;
    }
    try {
      const resp = await fetch(
        `/api/assessments/compare?id_a=${encodeURIComponent(idA)}&id_b=${encodeURIComponent(idB)}`
      );
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Comparison failed.");
      const c = data.comparison;
      box.hidden = false;
      box.innerHTML = `
        <strong>${escapeHtml(c.compared_app_name)}</strong> vs. baseline <strong>${escapeHtml(c.baseline_app_name)}</strong>
        <span class="tag tag-est" style="margin-left:6px;">estimated</span><br/>
        Yearly CO₂e diff: <strong>${fmtNum(c.yearly_co2e_diff_kg, 2, " kg")}</strong>
        (${c.yearly_co2e_reduction_pct != null ? `${c.yearly_co2e_reduction_pct}% reduction` : "—"}) ·
        Energy diff: <strong>${fmtNum(c.yearly_energy_diff_kwh, 2, " kWh")}</strong> ·
        Cost diff: <strong>${c.yearly_cost_diff_usd != null ? `$${fmtNum(c.yearly_cost_diff_usd, 2)}` : "—"}</strong><br/>
        <span class="mono-muted">${escapeHtml(c.note)}</span>`;
    } catch (err) {
      box.hidden = false;
      box.textContent = err.message || "Unable to compare assessments.";
    }
  });

  $("assessment-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("asmt-msg");
    msg.textContent = "";
    try {
      const resp = await fetch("/api/assessments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          app_name: $("asmt-name").value.trim(),
          model_size: $("asmt-size").value,
          requests_per_day: Number($("asmt-rpd").value),
          avg_input_tokens: Number($("asmt-in").value),
          avg_output_tokens: Number($("asmt-out").value),
          region: $("asmt-region").value.trim() || null,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Could not save assessment.");
      msg.style.color = "var(--accent)";
      msg.textContent = `Saved '${data.app_name}' — Est. ${data.yearly_co2e_kg} kg CO₂e/yr.`;
      $("asmt-name").value = "";
      loadAssessments();
    } catch (err) {
      msg.style.color = "var(--status-err)";
      msg.textContent = err.message;
    }
  });

  $("csv-upload-btn")?.addEventListener("click", async () => {
    const fileInput = $("csv-file-input");
    const msg = $("csv-result-msg");
    if (!fileInput.files || !fileInput.files[0]) {
      msg.textContent = "Select a CSV file first.";
      return;
    }
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    try {
      const resp = await fetch("/api/import/csv", { method: "POST", body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Import failed.");
      msg.textContent = `Imported ${data.imported} row(s), skipped ${data.skipped} (est. ${data.total_carbon_kg_co2e} kg CO₂e).`;
      loadReportPreview();
    } catch (err) {
      msg.textContent = err.message;
    }
  });

  // 6. SETTINGS
  async function loadSettings() {
    const health = await loadHealth();
    const provWrap = $("settings-providers");
    if (health && health.providers) {
      const p = health.providers;
      const entries = [
        ["Google Gemini", p.gemini_configured],
        ["Grok / Groq API", p.grok_configured],
        ["Local Ollama", p.ollama_enabled],
        ["Demo Simulation", p.demo_simulation_enabled],
      ];
      provWrap.innerHTML = entries
        .map(
          ([name, on]) => `
        <div class="provider-card">
          <strong>${escapeHtml(name)}</strong>
          <span class="tag ${on ? "tag-ok" : "tag-neutral"}">${on ? "Configured" : "Not configured"}</span>
        </div>`
        )
        .join("");
    }

    const tbody = $("settings-models-tbody");
    try {
      const resp = await fetch("/api/models");
      const data = await resp.json();
      const models = data.models || [];
      tbody.innerHTML = models
        .map(
          (m) => `
        <tr>
          <td><span class="mono">${escapeHtml(m.model_id)}</span></td>
          <td>${escapeHtml(m.display_name)}</td>
          <td>${escapeHtml(m.provider)}</td>
          <td>${escapeHtml(m.energy_tier)}</td>
          <td>${m.is_local ? "Local" : "Hosted"}</td>
          <td class="num">${escapeHtml(m.avg_latency_ms)} ms</td>
          <td><span class="tag ${m.available ? (m.is_simulated ? "tag-warn" : "tag-ok") : "tag-neutral"}">
            ${m.available ? (m.is_simulated ? "Demo Sim" : "Active") : "Unconfigured"}
          </span></td>
        </tr>`
        )
        .join("");
    } catch {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">Unable to load model catalog.</td></tr>`;
    }
  }

  // Auth session status in dashboard topbar
  async function loadCurrentUser() {
    const nameEl = $("user-display-name");
    const initEl = $("user-initials");
    const logoutBtn = $("logout-btn");
    const signinLink = $("signin-link");
    try {
      const resp = await fetch("/api/auth/me");
      if (!resp.ok) throw new Error("not signed in");
      const data = await resp.json();
      const user = data.user;
      if (user) {
        const name = user.full_name || user.email;
        if (nameEl) nameEl.textContent = user.is_demo ? `${name} (Demo)` : name;
        if (initEl) {
          initEl.textContent = name
            .split(/\s+/)
            .map((p) => p[0])
            .join("")
            .slice(0, 2)
            .toUpperCase();
        }
        if (logoutBtn) logoutBtn.hidden = false;
        if (signinLink) signinLink.hidden = true;
      }
    } catch {
      if (logoutBtn) logoutBtn.hidden = true;
      if (signinLink) signinLink.hidden = false;
    }
  }

  $("logout-btn")?.addEventListener("click", async () => {
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      window.location.href = "/login";
    }
  });

  // Initial load
  loadCurrentUser();
  loadHealth();
  loadOverview();
})();
