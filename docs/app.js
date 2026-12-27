const STATUS_KEY = "ai_job_hunt_status_overrides_v1";
const STATUS_OPTIONS = ["Not Applied", "Applied", "Replied", "Interview", "Skipped"];

let state = {
  data: null,
  tab: "matches",
  query: "",
  overrides: loadOverrides(),
};

function loadOverrides() {
  try {
    return JSON.parse(localStorage.getItem(STATUS_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveOverride(id, status) {
  state.overrides[id] = { status, updatedAt: new Date().toISOString().slice(0, 10) };
  localStorage.setItem(STATUS_KEY, JSON.stringify(state.overrides));
  showToast(`Saved status: ${status}`);
  render();
}

function getEffectiveStatus(item) {
  return state.overrides[item.id]?.status || item.status || "Not Applied";
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2000);
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(`${label} copied!`);
  } catch {
    showToast("Copy blocked by browser.");
  }
}

function scoreClass(score, threshold) {
  if (score >= threshold) return "score-high";
  if (score >= 3.0) return "score-mid";
  return "score-low";
}

function renderFunnel() {
  const f = state.data?.funnel || {};
  const threshold = state.data?.min_score_threshold ?? 4.0;
  document.getElementById("stat-checked").textContent = f.total_checked ?? 0;
  document.getElementById("stat-unique").textContent = f.deduplicated ?? 0;
  document.getElementById("stat-open").textContent = f.still_open ?? 0;
  document.getElementById("stat-scored").textContent = f.scored ?? 0;
  document.getElementById("stat-matches").textContent = f.matches_4plus ?? 0;

  const updated = f.updated_at ? new Date(f.updated_at).toLocaleString() : "Not run yet";
  const roles = (state.data?.target_titles || []).join(", ");
  document.getElementById("meta-line").textContent =
    `Threshold ≥ ${threshold.toFixed(2)}/5.00 · ${roles || "Configure profile.yaml"} · Updated: ${updated}`;
}

function render() {
  const container = document.getElementById("jobs-list");
  if (!state.data) return;

  const threshold = state.data.min_score_threshold ?? 4.0;
  const tracker = state.data.tracker || [];
  const allScored = state.data.all_scored || [];
  const today = new Date().toISOString().slice(0, 10);

  let items = [];
  if (state.tab === "matches") {
    items = tracker.filter((x) => Number(x.score) >= threshold);
  } else if (state.tab === "applied") {
    items = tracker.filter((x) => ["Applied", "Replied", "Interview"].includes(getEffectiveStatus(x)));
  } else if (state.tab === "followup") {
    items = tracker.filter((x) => {
      const st = getEffectiveStatus(x);
      return st === "Applied" && (x.followup_3d_date <= today || x.followup_7d_date <= today);
    });
  } else {
    items = allScored;
  }

  const q = state.query.trim().toLowerCase();
  if (q) {
    items = items.filter((x) =>
      `${x.company} ${x.title} ${x.location} ${x.reason} ${x.biggest_gap}`.toLowerCase().includes(q)
    );
  }

  if (items.length === 0) {
    const hints = {
      matches: `No roles ≥ ${threshold.toFixed(2)}/5.00 yet. Add your real CV to cv/master_cv.md, configure config/profile.yaml, and run the pipeline (or trigger GitHub Actions).`,
      applied: "No roles marked Applied yet.",
      followup: "No 3-day or 7-day follow-ups due today.",
      all: "No scored jobs yet.",
    };
    container.innerHTML = `<div class="empty-card">${esc(hints[state.tab])}</div>`;
    return;
  }

  container.innerHTML = items.map((j) => {
    const status = getEffectiveStatus(j);
    const sc = Number(j.score || 0);
    const isHigh = sc >= threshold;
    const url = j.official_url || j.url || "";
    const hasDrafts = state.tab !== "all";

    const badges = [];
    if (j.is_remote) badges.push(`<span class="badge badge-blue">Remote</span>`);
    if (j.is_staffing_agency) badges.push(`<span class="badge badge-warn">⚠️ Staffing Agency</span>`);
    if (j.role_mismatch_warning) badges.push(`<span class="badge badge-danger">⚠️ Same Title / Wrong Job</span>`);
    if (j.truth_audit?.truth_check_passed) badges.push(`<span class="badge badge-ok">Truth Check Passed</span>`);
    if (j.followup_3d_date && status === "Applied") {
      badges.push(`<span class="badge badge-blue">Follow-up: ${esc(j.followup_3d_date)} / ${esc(j.followup_7d_date)}</span>`);
    }

    const statusSelect = hasDrafts
      ? `<select class="status-select" data-id="${esc(j.id)}">
           ${STATUS_OPTIONS.map((o) => `<option value="${esc(o)}" ${o === status ? "selected" : ""}>${esc(o)}</option>`).join("")}
         </select>`
      : "";

    const draftSection = hasDrafts
      ? `<details>
           <summary>View Draft Notes, Referral & Form Answers</summary>
           ${j.hiring_manager_note ? `
             <div class="detail-block"><strong>Hiring Manager Note:</strong>
               <div class="draft-box">${esc(j.hiring_manager_note)}</div>
               <button class="btn btn-secondary btn-sm copy-btn" data-label="HM Note" data-text="${esc(j.hiring_manager_note)}" style="margin-top:6px;">Copy HM Note</button>
             </div>` : ""}
           ${j.referral_request_message ? `
             <div class="detail-block"><strong>Referral Request (36× better odds):</strong>
               <div class="draft-box">${esc(j.referral_request_message)}</div>
               <button class="btn btn-secondary btn-sm copy-btn" data-label="Referral Note" data-text="${esc(j.referral_request_message)}" style="margin-top:6px;">Copy Referral Note</button>
             </div>` : ""}
           ${j.followup_3d_message ? `
             <div class="detail-block"><strong>3-Day Follow-Up Note:</strong>
               <div class="draft-box">${esc(j.followup_3d_message)}</div>
               <button class="btn btn-secondary btn-sm copy-btn" data-label="Follow-up Note" data-text="${esc(j.followup_3d_message)}" style="margin-top:6px;">Copy Follow-Up</button>
             </div>` : ""}
         </details>`
      : "";

    return `
      <article class="card ${isHigh ? "high-match" : ""}">
        <div class="card-head">
          <div>
            <h2 class="card-title">${esc(j.title)}</h2>
            <div class="card-meta">${esc(j.company)} · ${esc(j.location || "Location unspecified")} · ${esc(j.source || "")}</div>
          </div>
          <span class="score-pill ${scoreClass(sc, threshold)}">${sc.toFixed(2)} / 5.00</span>
        </div>
        ${badges.length ? `<div class="badges">${badges.join("")}</div>` : ""}
        ${j.reason ? `<div class="detail-block"><strong>Why it fits:</strong> ${esc(j.reason)}</div>` : ""}
        ${j.biggest_gap ? `<div class="detail-block"><strong>Biggest gap to prep:</strong> ${esc(j.biggest_gap)}</div>` : ""}
        ${j.role_mismatch_warning ? `<div class="detail-block" style="color:#fca5a5;"><strong>Mismatch Warning:</strong> ${esc(j.role_mismatch_warning)}</div>` : ""}
        <div class="actions">
          ${url ? `<a class="btn btn-primary" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open Official Link (Apply Yourself)</a>` : ""}
          ${statusSelect}
        </div>
        ${draftSection}
      </article>
    `;
  }).join("");

  container.querySelectorAll(".status-select").forEach((sel) => {
    sel.addEventListener("change", (e) => saveOverride(e.target.dataset.id, e.target.value));
  });
  container.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", () => copyText(btn.dataset.text, btn.dataset.label));
  });
}

function exportCSV() {
  const rows = state.data?.tracker || [];
  if (!rows.length) { showToast("No tracked rows to export."); return; }
  const cols = ["score", "company", "title", "location", "status", "date_found", "followup_3d_date", "followup_7d_date", "official_url", "biggest_gap"];
  const csv = [
    cols.join(","),
    ...rows.map((r) => {
      const merged = { ...r, status: getEffectiveStatus(r) };
      return cols.map((c) => `"${String(merged[c] ?? "").replace(/"/g, '""')}"`).join(",");
    }),
  ].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `ai-job-hunt-tracker-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
}

async function init() {
  try {
    const resp = await fetch("data.json?t=" + Date.now());
    state.data = await resp.json();
  } catch {
    state.data = { funnel: {}, tracker: [], all_scored: [], min_score_threshold: 4.0 };
  }
  renderFunnel();
  render();

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      state.tab = tab.dataset.tab;
      render();
    });
  });

  document.getElementById("search-input").addEventListener("input", (e) => {
    state.query = e.target.value;
    render();
  });

  document.getElementById("export-csv-btn").addEventListener("click", exportCSV);
}

init();
