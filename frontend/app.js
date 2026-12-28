/* app.js — JalRakshak frontend logic (talks to the Flask REST API) */
const API = "/api";
const $ = s => document.querySelector(s);
const j = (u, o) => fetch(u, o).then(r => r.json());
const kld = v => (v).toFixed(1) + " kL/day";

/* ---------------- tab navigation ---------------- */
const loaded = {};
document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.remove("active"));
  document.querySelectorAll(".view").forEach(x => x.classList.remove("active"));
  t.classList.add("active");
  const name = t.dataset.tab;
  $("#view-" + name).classList.add("active");
  route(name);
}));

function route(name) {
  if (name === "overview") loadOverview();
  else if (name === "monitoring") loadMonitoring();
  else if (name === "detection") loadDetection();
  else if (name === "ml") loadML();
  else if (name === "reports") loadReports();
  else if (name === "impact") loadImpact();
}

/* ---------------- OVERVIEW ---------------- */
async function loadOverview() {
  const d = await j(`${API}/overview`);
  const k = d.kpis;
  $("#kpiRow").innerHTML = `
    <div class="kpi"><div class="val">${k.zones}</div><div class="lbl">Zones monitored</div></div>
    <div class="kpi warn"><div class="val">${k.active_leaks}</div><div class="lbl">Active leak alerts</div></div>
    <div class="kpi accent"><div class="val">${k.water_lost_kld}</div><div class="lbl">Est. water lost (kL/day)</div></div>
    <div class="kpi"><div class="val">${k.open_reports}</div><div class="lbl">Open citizen reports</div></div>`;
  $("#topLeakAlert").innerHTML = d.top_leak
    ? `<div class="alert">⚠️ Largest active leak: <b>${d.top_leak.zone}</b> — ~${d.top_leak.loss_kld} kL/day. Prioritise this zone.</div>`
    : `<div class="alert ok">No active leaks detected.</div>`;
  hbar($("#lossChart"), d.loss_by_zone.map(z => ({ label: z.zone, value: z.loss_kld, color: "#c0392b" })),
    { fmt: v => v + " kL" });
  areaChart($("#profileChart"), d.flow_profile, { band: [2, 4] });
}

/* ---------------- MONITORING ---------------- */
let zonesCache = null;
async function getZones() { if (!zonesCache) zonesCache = await j(`${API}/zones`); return zonesCache; }

async function loadMonitoring() {
  const zones = await getZones();
  const sel = $("#zoneSelect");
  if (!sel.options.length) {
    sel.innerHTML = zones.map(z => `<option value="${z.id}">${z.name}</option>`).join("");
    sel.addEventListener("change", () => drawZone(sel.value));
  }
  drawZone(sel.value || zones[0].id);
}
async function drawZone(id) {
  $("#flowChart").innerHTML = '<p class="loading">Loading…</p>';
  const d = await j(`${API}/zone/${id}/readings`);
  const r = d.detection;
  $("#zoneDetection").innerHTML = r.leak
    ? `<div class="alert">🚨 Leak signature — baseline MNF ${r.baseline_mnf} L/h rose to ~${r.current_mnf} L/h from ${r.est_start}. Est. loss ≈ ${(r.est_loss_lpd/1000).toFixed(1)} kL/day (${r.severity}, confidence ${r.confidence}).</div>`
    : `<div class="alert ok">No leak signature — night-flow minimum is stable.</div>`;
  flowChart($("#flowChart"), d.series, d.mnf);
}

/* ---------------- DETECTION ---------------- */
async function loadDetection() {
  $("#detectionTable").innerHTML = '<p class="loading">Running detection…</p>';
  const rows = await j(`${API}/detection`);
  const leaks = await j(`${API}/leaks`);
  let html = `<table><thead><tr><th>Zone</th><th>Locality</th><th>Status</th><th>Severity</th>
    <th>Est. start</th><th>Loss (kL/day)</th><th>Confidence</th><th>ML check</th></tr></thead><tbody>`;
  rows.forEach(r => {
    html += `<tr>
      <td>${r.zone}</td><td>${r.locality}</td>
      <td>${r.leak ? '<span class="tag leak">LEAK</span>' : '<span class="tag ok">OK</span>'}</td>
      <td>${r.leak ? r.severity : '—'}</td>
      <td>${r.leak ? r.est_start : '—'}</td>
      <td>${r.leak ? r.est_loss_kld : '0'}</td>
      <td>${r.leak ? r.confidence : '—'}</td>
      <td>${r.ml_anomaly ? '<span class="tag prog">anomaly</span>' : '—'}</td></tr>`;
  });
  html += `</tbody></table>`;

  const open = leaks.filter(l => l.status === "Open");
  if (open.length) {
    html += `<h4 style="margin-top:18px">Manage active leaks</h4>`;
    open.forEach(l => {
      html += `<div class="report-item"><b>${l.zone_name}</b> — ${(l.est_loss_lpd/1000).toFixed(1)} kL/day
        <span class="tag open">${l.status}</span>
        <button class="mini-btn" onclick="setLeak(${l.id},'In Progress')">Crew dispatched</button>
        <button class="mini-btn" onclick="setLeak(${l.id},'Repaired')">Repaired</button></div>`;
    });
  }
  $("#detectionTable").innerHTML = html;
}
async function setLeak(id, status) {
  await j(`${API}/leak/${id}/status`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }) });
  loadDetection();
}

/* ---------------- ML ---------------- */
async function loadML() {
  if (loaded.ml) return;
  $("#mlTable").innerHTML = '<p class="loading">Training & benchmarking models… (a few seconds)</p>';
  const d = await j(`${API}/ml`);
  loaded.ml = true;
  $("#mlSummary").innerHTML = `
    <div class="kpi accent"><div class="val">${d.best}</div><div class="lbl">Best model</div></div>
    <div class="kpi"><div class="val">${topF1(d)}</div><div class="lbl">Best F1</div></div>
    <div class="kpi"><div class="val">${d.cv_f1_mean}±${d.cv_f1_std}</div><div class="lbl">5-fold CV F1</div></div>
    <div class="kpi"><div class="val">${d.n_samples}</div><div class="lbl">Zone-day samples</div></div>`;
  let t = `<table><thead><tr><th>Model</th><th>Precision</th><th>Recall</th><th>F1</th><th>ROC-AUC</th></tr></thead><tbody>`;
  d.models.forEach(m => {
    const best = m.model === d.best;
    t += `<tr class="${best ? 'best-row' : ''}"><td>${m.model}${best ? ' ★' : ''}</td>
      <td>${fmt(m.precision)}</td><td>${fmt(m.recall)}</td><td>${fmt(m.f1)}</td><td>${fmt(m.roc_auc)}</td></tr>`;
  });
  t += `</tbody></table>`;
  $("#mlTable").innerHTML = t;
  drawCM(d.confusion_matrix);
  hbar($("#impChart"), d.feature_importance.slice(0, 7).map(f => ({
    label: f.feature, value: +f.importance.toFixed(3), color: "#1f6f9f" })), { fmt: v => v.toFixed(2) });
}
function topF1(d) { const b = d.models.find(m => m.model === d.best); return b ? fmt(b.f1) : "—"; }
function fmt(v) { return v == null ? "—" : (+v).toFixed(3); }
function drawCM(cm) {
  const max = Math.max(...cm.flat());
  const col = v => `rgba(31,111,159,${0.15 + 0.85 * (v / (max || 1))})`;
  $("#cmBox").innerHTML = `<div class="cm-grid">
    <div></div><div class="cm-lbl">Pred: No leak</div><div class="cm-lbl">Pred: Leak</div>
    <div class="cm-lbl">Actual:<br>No leak</div>
    <div class="cm-cell" style="background:${col(cm[0][0])}">${cm[0][0]}</div>
    <div class="cm-cell" style="background:${col(cm[0][1])}">${cm[0][1]}</div>
    <div class="cm-lbl">Actual:<br>Leak</div>
    <div class="cm-cell" style="background:${col(cm[1][0])}">${cm[1][0]}</div>
    <div class="cm-cell" style="background:${col(cm[1][1])}">${cm[1][1]}</div>
  </div>`;
}

/* ---------------- CITIZEN REPORTS ---------------- */
async function loadReports() {
  const zones = await getZones();
  const sel = $("#repZone");
  if (!sel.options.length) sel.innerHTML = zones.map(z => `<option value="${z.id}">${z.name}</option>`).join("");
  renderReports();
}
async function renderReports() {
  const rows = await j(`${API}/reports`);
  const openN = rows.filter(r => r.status !== "Resolved").length;
  let html = `<p class="hint">${openN} open / ${rows.length} total</p>`;
  if (!rows.length) html += '<p class="hint">No reports yet.</p>';
  rows.forEach(r => {
    const cls = r.status === "Resolved" ? "done" : r.status === "In Progress" ? "prog" : "open";
    html += `<div class="report-item">
      <b>${r.zone_name}</b> <span class="tag ${cls}">${r.status}</span>
      <div>${r.description || ''}</div>
      <div class="meta">${r.location || 'n/a'} · ${r.reporter || 'Anonymous'} · filed ${r.filed_on}</div>
      ${r.status !== "Resolved" ? `<div style="margin-top:6px">
        <button class="mini-btn" onclick="setReport(${r.id},'In Progress')">In progress</button>
        <button class="mini-btn" onclick="setReport(${r.id},'Resolved')">Resolved</button></div>` : ''}
    </div>`;
  });
  $("#reportsList").innerHTML = html;
}
async function setReport(id, status) {
  await j(`${API}/report/${id}/status`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }) });
  renderReports();
}
$("#reportForm").addEventListener("submit", async e => {
  e.preventDefault();
  const body = { zone_id: $("#repZone").value, reporter: $("#repName").value || "Anonymous",
    location: $("#repLoc").value, description: $("#repDesc").value };
  if (!body.description.trim()) return;
  await j(`${API}/reports`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) });
  $("#repMsg").textContent = "Submitted ✓"; $("#repMsg").style.color = "#1e9e6a";
  e.target.reset();
  setTimeout(() => $("#repMsg").textContent = "", 2500);
  renderReports();
});

/* ---------------- IMPACT ---------------- */
let impactRows = [];
async function loadImpact() {
  const leaks = await j(`${API}/leaks`);
  const open = leaks.filter(l => l.status === "Open");
  const total = open.reduce((s, l) => s + l.est_loss_lpd, 0);
  $("#impactSummary").innerHTML = `
    <div class="kpi accent"><div class="val">${(total/1000).toFixed(1)}</div><div class="lbl">Total loss (kL/day)</div></div>
    <div class="kpi"><div class="val">${(total*365/1e6).toFixed(2)}</div><div class="lbl">Million L/year if unrepaired</div></div>
    <div class="kpi warn"><div class="val">${open.length}</div><div class="lbl">Open leaks</div></div>`;
  impactRows = open.map(l => ({ Zone: l.zone_name, Locality: l.locality_type, Severity: l.severity,
    Start: l.est_start, LosskLday: (l.est_loss_lpd/1000).toFixed(2), Confidence: l.confidence }));
  let t = `<table><thead><tr><th>Zone</th><th>Locality</th><th>Severity</th><th>Est. start</th>
    <th>Loss (kL/day)</th><th>Confidence</th></tr></thead><tbody>`;
  impactRows.forEach(r => t += `<tr><td>${r.Zone}</td><td>${r.Locality}</td><td>${r.Severity}</td>
    <td>${r.Start}</td><td>${r.LosskLday}</td><td>${r.Confidence}</td></tr>`);
  t += `</tbody></table>`;
  $("#impactTable").innerHTML = open.length ? t : '<p class="hint">No active leaks.</p>';
}
$("#csvBtn").addEventListener("click", () => {
  if (!impactRows.length) return;
  const cols = Object.keys(impactRows[0]);
  const csv = [cols.join(","), ...impactRows.map(r => cols.map(c => r[c]).join(","))].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = "leak_report.csv"; a.click();
});

/* ---------------- re-seed ---------------- */
$("#reseedBtn").addEventListener("click", async () => {
  $("#reseedBtn").textContent = "Re-simulating…";
  await j(`${API}/seed`, { method: "POST" });
  zonesCache = null; loaded.ml = false;
  $("#reseedBtn").textContent = "↻ Re-simulate";
  route(document.querySelector(".tab.active").dataset.tab);
});

/* ---------------- init ---------------- */
loadOverview();
