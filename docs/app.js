const OVERRIDES_KEY = "career_ops_status_overrides_v2";
const STATUS_OPTIONS = ["Not Applied", "Saved", "Applied", "Replied", "Interview", "Skipped"];

let state = {
  data: null,
  view: "pipeline",
  stage: "evaluated",
  trackChip: "all",
  overrides: loadOverrides(),
};

function loadOverrides() {
  try {
    return JSON.parse(localStorage.getItem(OVERRIDES_KEY) || "{}");
  } catch {
    return {};
  }
}

function setStatus(id, status) {
  state.overrides[id] = { status, updatedAt: new Date().toISOString().slice(0, 10) };
  localStorage.setItem(OVERRIDES_KEY, JSON.stringify(state.overrides));
  showToast(`Marked as ${status}`);
  render();
}

function getStatus(item) {
  return state.overrides[item.id]?.status || item.status || "Not Applied";
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function linkify(text) {
  return esc(text).replace(
    /(https?:\/\/[^\s|<>]+)/g,
    (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`
  );
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2000);
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(`${label} copied`);
  } catch {
    showToast("Copy blocked by browser");
  }
}

function scoreClass(score, threshold) {
  if (score === undefined || score === null || score === "") return "score-none";
  const n = Number(score);
  if (n >= threshold) return "score-high";
  if (n >= 3.0) return "score-mid";
  return "score-low";
}

function initials(company) {
  const words = String(company || "?").trim().split(/\s+/);
  return words.slice(0, 2).map((w) => w[0] || "").join("").toUpperCase() || "?";
}

function matchesTrack(job) {
  if (state.trackChip === "all") return true;
  const hay = `${job.title || ""} ${job.reason || ""}`.toLowerCase();
  if (state.trackChip === "da") return /analyst|bi |power bi|sql|reporting|intelligence/.test(hay);
  if (state.trackChip === "ds") return /data scien|machine learning|\bml\b|\bnlp\b|\bai\b|deep learning/.test(hay);
  return true;
}

function mergedEvaluated() {
  const tracker = state.data?.tracker || [];
  const allScored = state.data?.all_scored || [];
  const byId = new Map();
  for (const j of allScored) byId.set(j.id, { ...j, status: j.status || "Evaluated" });
  for (const t of tracker) byId.set(t.id, { ...(byId.get(t.id) || {}), ...t });
  return Array.from(byId.values()).sort((a, b) => Number(b.score || 0) - Number(a.score || 0));
}

function renderJobCard(j, { isInbox = false } = {}) {
  const threshold = state.data?.min_score_threshold ?? 4.0;
  const status = getStatus(j);
  const sc = isInbox ? null : Number(j.score || 0);
  const isHigh = sc !== null && sc >= threshold;
  const url = j.official_url || j.url || "";

  const badges = [];
  if (j.is_remote) badges.push(`<span class="badge b-blue">Remote</span>`);
  if (j.is_staffing_agency) badges.push(`<span class="badge b-warn">⚠️ Staffing Agency</span>`);
  if (j.role_mismatch_warning) badges.push(`<span class="badge b-danger">⚠️ Title Mismatch</span>`);
  if (j.truth_audit?.truth_check_passed) badges.push(`<span class="badge b-ok">✓ Truth Check Passed</span>`);
  if (j.open_check_note === "Open") badges.push(`<span class="badge b-ok">Still Open</span>`);
  if (status && !isInbox && status !== "Evaluated") {
    badges.push(`<span class="badge b-neutral">${esc(status)}</span>`);
  }

  const drafts = !isInbox && (j.hiring_manager_note || j.referral_request_message || j.followup_3d_message)
    ? `<details>
         <summary>View Drafts, Referral & Follow-up Notes</summary>
         ${j.hiring_manager_note ? `
           <div class="job-body"><strong>Hiring Manager Note</strong>
             <div class="draft-box">${esc(j.hiring_manager_note)}</div>
             <button class="btn btn-outline btn-sm copy-btn" style="margin-top:6px;" data-label="HM Note" data-text="${esc(j.hiring_manager_note)}">Copy HM Note</button>
           </div>` : ""}
         ${j.referral_request_message ? `
           <div class="job-body"><strong>Referral Request (weak-tie message)</strong>
             <div class="draft-box">${esc(j.referral_request_message)}</div>
             <button class="btn btn-outline btn-sm copy-btn" style="margin-top:6px;" data-label="Referral Note" data-text="${esc(j.referral_request_message)}">Copy Referral</button>
           </div>` : ""}
         ${j.followup_3d_message ? `
           <div class="job-body"><strong>Follow-up Draft (3-day: ${esc(j.followup_3d_date || "—")} / 7-day: ${esc(j.followup_7d_date || "—")})</strong>
             <div class="draft-box">${esc(j.followup_3d_message)}</div>
             <button class="btn btn-outline btn-sm copy-btn" style="margin-top:6px;" data-label="Follow-up" data-text="${esc(j.followup_3d_message)}">Copy Follow-up</button>
           </div>` : ""}
       </details>`
    : "";

  return `
    <article class="job-card ${isHigh ? "match-high" : ""}">
      <div class="job-top">
        <div class="job-head-left">
          <div class="co-avatar">${esc(initials(j.company))}</div>
          <div>
            <h3 class="job-title">${esc(j.company)} · ${esc(j.title)}</h3>
            <div class="job-meta">
              ${esc(j.location || "Location unspecified")}
              ${j.date_posted ? ` · Posted ${esc(j.date_posted)}` : ""}
              ${j.source ? ` · ${esc(j.source)}` : ""}
            </div>
          </div>
        </div>
        <span class="score-pill ${scoreClass(sc, threshold)}">
          ${sc === null ? "not scored" : `${sc.toFixed(2)} / 5.00`}
        </span>
      </div>
      ${badges.length ? `<div class="badges">${badges.join("")}</div>` : ""}
      ${j.reason ? `<div class="job-body"><strong>Why it fits:</strong> ${esc(j.reason)}</div>` : ""}
      ${j.biggest_gap ? `<div class="job-body"><strong>Biggest gap:</strong> ${esc(j.biggest_gap)}</div>` : ""}
      ${j.role_mismatch_warning ? `<div class="job-body" style="color:var(--danger);"><strong>Mismatch check:</strong> ${esc(j.role_mismatch_warning)}</div>` : ""}
      <div class="job-actions">
        ${url ? `<a class="btn ${isHigh ? "btn-ok" : "btn-outline"} btn-sm" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${isHigh ? "Apply Yourself ↗" : "Open Posting ↗"}</a>` : ""}
        <button class="btn btn-outline btn-sm status-btn" data-id="${esc(j.id)}" data-status="Saved">Save</button>
        <button class="btn btn-ghost btn-sm status-btn" data-id="${esc(j.id)}" data-status="Skipped">✕ Skip</button>
        <select class="status-select" data-id="${esc(j.id)}" aria-label="Change status">
          ${STATUS_OPTIONS.map((o) => `<option value="${esc(o)}" ${o === status ? "selected" : ""}>${esc(o)}</option>`).join("")}
        </select>
      </div>
      ${drafts}
    </article>
  `;
}

function renderToday() {
  const f = state.data.funnel || {};
  const threshold = state.data.min_score_threshold ?? 4.0;
  const matches = mergedEvaluated().filter((j) => Number(j.score || 0) >= threshold);
  const due = (state.data.tracker || []).filter((j) => getStatus(j) === "Applied");

  return `
    <h1 class="page-title">Today</h1>
    <p class="page-subtitle">Morning digest for ${esc(state.data.candidate_name)} · Daily 8:00 AM IST email to ${esc(state.data.schedule?.email_to)}</p>
    <div class="kpi-grid">
      <div class="kpi-card"><span class="kpi-val">${f.total_checked ?? 0}</span><span class="kpi-lbl">Checked</span></div>
      <div class="kpi-card"><span class="kpi-val">${f.still_open ?? 0}</span><span class="kpi-lbl">Still Open</span></div>
      <div class="kpi-card"><span class="kpi-val">${f.scored ?? 0}</span><span class="kpi-lbl">Evaluated</span></div>
      <div class="kpi-card accent"><span class="kpi-val">${matches.length}</span><span class="kpi-lbl">≥ ${threshold.toFixed(2)} Matches</span></div>
      <div class="kpi-card"><span class="kpi-val">${due.length}</span><span class="kpi-lbl">Applied</span></div>
    </div>
    <h2 style="font-family:Georgia,serif;font-weight:500;margin:8px 0 12px;">Top Matches (≥ ${threshold.toFixed(2)} / 5.00)</h2>
    ${matches.length ? matches.map((j) => renderJobCard(j)).join("") : `<div class="empty-card">No roles ≥ ${threshold.toFixed(2)} yet. Check back after the 8:00 AM IST scan.</div>`}
  `;
}

function renderPipeline() {
  const threshold = state.data.min_score_threshold ?? 4.0;
  const inbox = (state.data.inbox || []).filter(matchesTrack);
  const evaluated = mergedEvaluated().filter(matchesTrack);
  const matches = evaluated.filter((j) => Number(j.score || 0) >= threshold);
  const saved = [...evaluated, ...inbox].filter((j) => getStatus(j) === "Saved");
  const applied = [...evaluated, ...inbox].filter((j) => ["Applied", "Replied", "Interview"].includes(getStatus(j)));
  const skipped = [...evaluated, ...inbox].filter((j) => getStatus(j) === "Skipped");

  const tabs = [
    { key: "evaluated", label: `EVALUATED ${evaluated.length}` },
    { key: "matches", label: `≥ ${threshold.toFixed(2)} ${matches.length}` },
    { key: "inbox", label: `INBOX ${inbox.length}` },
    { key: "saved", label: `SAVED ${saved.length}` },
    { key: "applied", label: `APPLIED ${applied.length}` },
    { key: "skipped", label: `SKIPPED ${skipped.length}` },
  ];

  let list = [];
  let hint = "";
  let isInbox = false;
  if (state.stage === "inbox") {
    list = inbox;
    isInbox = true;
    hint = "INBOX: Active roles found by scans that haven't been strictly AI-scored yet. Save, skip, or inspect.";
  } else if (state.stage === "matches") {
    list = matches;
    hint = `Roles scoring strictly ≥ ${threshold.toFixed(2)} / 5.00 against your real CV.`;
  } else if (state.stage === "saved") {
    list = saved;
    hint = "Roles you saved in this browser for review.";
  } else if (state.stage === "applied") {
    list = applied;
    hint = "Roles you marked Applied, Replied, or Interview.";
  } else if (state.stage === "skipped") {
    list = skipped;
    hint = "Roles you manually skipped.";
  } else {
    list = evaluated;
    hint = "All roles strictly evaluated out of 5.00 against your CV (including skips & mismatch warnings).";
  }

  return `
    <h1 class="page-title">Pipeline</h1>
    <p class="page-subtitle">${inbox.length} in inbox · ${matches.length} ≥ ${threshold.toFixed(2)} · ${applied.length} applied</p>

    <div class="chip-row">
      <button class="chip ${state.trackChip === "all" ? "active" : ""}" data-chip="all">All Tracks</button>
      <button class="chip ${state.trackChip === "da" ? "active" : ""}" data-chip="da">Data Analyst</button>
      <button class="chip ${state.trackChip === "ds" ? "active" : ""}" data-chip="ds">Data Scientist / ML</button>
    </div>

    <div class="stage-tabs">
      ${tabs.map((t) => `<button class="stage-tab ${state.stage === t.key ? "active" : ""}" data-stage="${t.key}">${t.label}</button>`).join("")}
    </div>

    <div class="hint-bar">
      <span>${esc(hint)}</span>
      <span>Human-in-the-loop: always press Apply yourself.</span>
    </div>

    ${list.length ? list.map((j) => renderJobCard(j, { isInbox: isInbox || j.score === undefined })).join("") : `<div class="empty-card">Nothing in this stage right now.</div>`}
  `;
}

function renderExplore() {
  const all = [...mergedEvaluated(), ...(state.data.inbox || [])];
  return `
    <h1 class="page-title">Explore</h1>
    <p class="page-subtitle">Browse all ${all.length} discovered &amp; evaluated openings across sources.</p>
    <div style="margin-top:16px;">
      ${all.slice(0, 60).map((j) => renderJobCard(j, { isInbox: j.score === undefined })).join("")}
    </div>
  `;
}

function renderScans() {
  const s = state.data.schedule || {};
  const f = state.data.funnel || {};
  return `
    <h1 class="page-title">Scheduled scans</h1>
    <p class="page-subtitle">Automated cloud schedule running on GitHub Actions even when your laptop is off.</p>
    <div class="section-card" style="margin-top:18px;">
      <h3 style="margin:0 0 8px;">Daily Morning Rule</h3>
      <p style="margin:0 0 6px;"><strong>Schedule:</strong> ${esc(s.label || "Daily at 8:00 AM IST")}</p>
      <p style="margin:0 0 6px;"><strong>Cron (UTC):</strong> <code>${esc(s.cron_utc || "30 2 * * *")}</code></p>
      <p style="margin:0 0 6px;"><strong>Email Delivery:</strong> ${s.email_enabled ? "Enabled" : "Disabled"} → ${esc(s.email_to)}</p>
      <p style="margin:0 0 6px;"><strong>Auto-Apply:</strong> Never (human-in-the-loop only)</p>
      <p style="margin:0;"><strong>Last Funnel Run:</strong> ${f.total_checked ?? 0} checked → ${f.deduplicated ?? 0} unique → ${f.still_open ?? 0} open → ${f.scored ?? 0} scored → <strong>${f.matches_4plus ?? 0} ≥ 4.00</strong></p>
      <div style="margin-top:14px;">
        <a class="btn btn-primary btn-sm" href="${esc(s.repo_url || "#")}/actions" target="_blank" rel="noopener noreferrer">Run Now on GitHub Actions ↗</a>
      </div>
    </div>
  `;
}

function renderFollowups() {
  const tracked = state.data.tracker || [];
  return `
    <h1 class="page-title">Follow-ups</h1>
    <p class="page-subtitle">3-day and 7-day follow-up queue plus referral request templates (weak-tie referrals yield ~36× more offers).</p>
    <div style="margin-top:18px;">
      ${tracked.length ? tracked.map((j) => `
        <div class="section-card">
          <div class="job-top">
            <div>
              <h3 class="job-title">${esc(j.company)} · ${esc(j.title)}</h3>
              <div class="job-meta">Status: <strong>${esc(getStatus(j))}</strong> · 3-day: ${esc(j.followup_3d_date)} · 7-day: ${esc(j.followup_7d_date)}</div>
            </div>
            <span class="score-pill score-high">${Number(j.score || 0).toFixed(2)} / 5.00</span>
          </div>
          ${j.followup_3d_message ? `<div class="job-body"><strong>Polite Follow-Up Note</strong><div class="draft-box">${esc(j.followup_3d_message)}</div><button class="btn btn-outline btn-sm copy-btn" style="margin-top:6px;" data-label="Follow-up" data-text="${esc(j.followup_3d_message)}">Copy Follow-up</button></div>` : ""}
          ${j.referral_request_message ? `<div class="job-body" style="margin-top:12px;"><strong>Referral Message</strong><div class="draft-box">${esc(j.referral_request_message)}</div><button class="btn btn-outline btn-sm copy-btn" style="margin-top:6px;" data-label="Referral" data-text="${esc(j.referral_request_message)}">Copy Referral</button></div>` : ""}
        </div>
      `).join("") : `<div class="empty-card">No ≥ 4.00 roles queued for follow-up yet.</div>`}
    </div>
  `;
}

function renderPortals() {
  const p = state.data.portals || {};
  const ats = p.ats_boards || {};
  return `
    <h1 class="page-title">Portals</h1>
    <p class="page-subtitle">All active job sources feeding your daily morning scan.</p>
    <div class="kpi-grid">
      <div class="kpi-card"><span class="kpi-val">${(p.jobspy_sites || []).length}</span><span class="kpi-lbl">JobSpy Boards</span></div>
      <div class="kpi-card"><span class="kpi-val">${(ats.greenhouse || []).length}</span><span class="kpi-lbl">Greenhouse</span></div>
      <div class="kpi-card"><span class="kpi-val">${(ats.lever || []).length}</span><span class="kpi-lbl">Lever</span></div>
      <div class="kpi-card"><span class="kpi-val">${(ats.ashby || []).length}</span><span class="kpi-lbl">Ashby</span></div>
    </div>
    <div class="section-card">
      <p><strong>JobSpy boards:</strong> ${esc((p.jobspy_sites || []).join(", ") || "None")}</p>
      <p><strong>Greenhouse slugs:</strong> ${esc((ats.greenhouse || []).join(", ") || "None")}</p>
      <p><strong>Lever slugs:</strong> ${esc((ats.lever || []).join(", ") || "None")}</p>
      <p><strong>Ashby slugs:</strong> ${esc((ats.ashby || []).join(", ") || "None")}</p>
      <p><strong>Career-Ops export:</strong> <code>${esc(p.career_ops_export || "Not connected")}</code></p>
    </div>
  `;
}

function renderAnalytics() {
  const f = state.data.funnel || {};
  const scored = state.data.all_scored || [];
  const maxVal = Math.max(1, f.total_checked || 1);
  const rows = [
    ["Checked", f.total_checked || 0],
    ["Unique", f.deduplicated || 0],
    ["Still Open", f.still_open || 0],
    ["Scored", f.scored || 0],
    ["≥ 4.00", f.matches_4plus || 0],
  ];
  const buckets = {
    "4.00–5.00": scored.filter((j) => Number(j.score) >= 4.0).length,
    "3.00–3.99": scored.filter((j) => Number(j.score) >= 3.0 && Number(j.score) < 4.0).length,
    "2.00–2.99": scored.filter((j) => Number(j.score) >= 2.0 && Number(j.score) < 3.0).length,
    "0.00–1.99": scored.filter((j) => Number(j.score) < 2.0).length,
  };
  const maxB = Math.max(1, ...Object.values(buckets));

  return `
    <h1 class="page-title">Analytics</h1>
    <p class="page-subtitle">Your live funnel &amp; strict AI scoring distribution.</p>
    <div class="section-card" style="margin-top:18px;">
      <h3 style="margin:0 0 12px;">Search Funnel</h3>
      ${rows.map(([lbl, val]) => `
        <div class="bar-row">
          <span>${lbl}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, Math.round((val / maxVal) * 100))}%"></div></div>
          <strong style="text-align:right;">${val}</strong>
        </div>
      `).join("")}
    </div>
    <div class="section-card">
      <h3 style="margin:0 0 12px;">Score Distribution (${scored.length} scored)</h3>
      ${Object.entries(buckets).map(([lbl, val]) => `
        <div class="bar-row">
          <span>${lbl}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((val / maxB) * 100)}%;background:${lbl.startsWith("4") ? "var(--ok)" : "var(--accent)"};"></div></div>
          <strong style="text-align:right;">${val}</strong>
        </div>
      `).join("")}
    </div>
  `;
}

function renderCV() {
  const cv = state.data.master_cv_md || "No master CV loaded.";
  return `
    <h1 class="page-title">CV</h1>
    <p class="page-subtitle">Master Truth Source — every tailored PDF &amp; Hiring Manager note uses ONLY facts listed here.</p>
    <div class="cv-panel" style="margin-top:18px;">${linkify(cv)}</div>
  `;
}

function render() {
  if (!state.data) return;
  const root = document.getElementById("view-root");
  const views = {
    today: renderToday,
    explore: renderExplore,
    scans: renderScans,
    pipeline: renderPipeline,
    followups: renderFollowups,
    portals: renderPortals,
    analytics: renderAnalytics,
    cv: renderCV,
  };
  root.innerHTML = (views[state.view] || renderPipeline)();

  document.querySelectorAll(".nav-item, .bottom-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.view === state.view);
  });

  root.querySelectorAll(".stage-tab").forEach((btn) => {
    btn.addEventListener("click", () => { state.stage = btn.dataset.stage; render(); });
  });
  root.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => { state.trackChip = btn.dataset.chip; render(); });
  });
  root.querySelectorAll(".status-btn").forEach((btn) => {
    btn.addEventListener("click", () => setStatus(btn.dataset.id, btn.dataset.status));
  });
  root.querySelectorAll(".status-select").forEach((sel) => {
    sel.addEventListener("change", (e) => setStatus(e.target.dataset.id, e.target.value));
  });
  root.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", () => copyText(btn.dataset.text, btn.dataset.label));
  });
}

function openSearch() {
  const modal = document.getElementById("search-modal");
  modal.hidden = false;
  const input = document.getElementById("global-search-input");
  input.value = "";
  input.focus();
  renderSearchResults("");
}

function closeSearch() {
  document.getElementById("search-modal").hidden = true;
}

function renderSearchResults(query) {
  const res = document.getElementById("global-search-results");
  const q = query.trim().toLowerCase();
  const pool = [...mergedEvaluated(), ...(state.data?.inbox || [])];
  const hits = q
    ? pool.filter((j) => `${j.company} ${j.title} ${j.location} ${j.reason || ""}`.toLowerCase().includes(q)).slice(0, 20)
    : pool.slice(0, 12);
  res.innerHTML = hits.length
    ? hits.map((j) => `
        <a class="search-hit" href="${esc(j.official_url || "#")}" target="_blank" rel="noopener noreferrer">
          <div><strong>${esc(j.company)}</strong> · ${esc(j.title)}<div class="job-meta">${esc(j.location || "")}</div></div>
          <span class="score-pill ${scoreClass(j.score, state.data?.min_score_threshold ?? 4)}">${j.score !== undefined ? Number(j.score).toFixed(2) : "inbox"}</span>
        </a>
      `).join("")
    : `<div class="empty-card" style="margin:8px;">No matching roles found.</div>`;
}

function exportCSV() {
  const rows = state.data?.tracker || [];
  if (!rows.length) { showToast("No tracked rows yet"); return; }
  const cols = ["score", "company", "title", "location", "status", "date_found", "followup_3d_date", "followup_7d_date", "official_url", "biggest_gap"];
  const csv = [
    cols.join(","),
    ...rows.map((r) => {
      const m = { ...r, status: getStatus(r) };
      return cols.map((c) => `"${String(m[c] ?? "").replace(/"/g, '""')}"`).join(",");
    }),
  ].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8;" }));
  a.download = `career-ops-tracker-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
}

function toggleSidebar(open) {
  document.getElementById("sidebar").classList.toggle("open", open);
  document.getElementById("sidebar-backdrop").classList.toggle("open", open);
}

async function init() {
  try {
    const resp = await fetch("data.json?t=" + Date.now());
    state.data = await resp.json();
  } catch {
    state.data = { funnel: {}, tracker: [], all_scored: [], inbox: [], min_score_threshold: 4.0 };
  }
  document.getElementById("sidebar-status").textContent =
    `${state.data.schedule?.label || "Daily 8:00 AM IST"} · Email ${state.data.schedule?.email_enabled ? "On" : "Off"}`;
  render();

  document.querySelectorAll(".nav-item, .bottom-item").forEach((el) => {
    el.addEventListener("click", () => {
      state.view = el.dataset.view;
      toggleSidebar(false);
      render();
    });
  });

  document.getElementById("open-sidebar-btn").addEventListener("click", () => toggleSidebar(true));
  document.getElementById("close-sidebar-btn").addEventListener("click", () => toggleSidebar(false));
  document.getElementById("sidebar-backdrop").addEventListener("click", () => toggleSidebar(false));
  document.getElementById("search-trigger").addEventListener("click", openSearch);
  document.getElementById("mobile-search-btn").addEventListener("click", openSearch);
  document.getElementById("close-search-btn").addEventListener("click", closeSearch);
  document.getElementById("global-search-input").addEventListener("input", (e) => renderSearchResults(e.target.value));
  document.getElementById("export-csv-btn").addEventListener("click", exportCSV);

  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openSearch();
    } else if (e.key === "Escape") {
      closeSearch();
    }
  });
}

init();
