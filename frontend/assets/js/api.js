// Shared helpers: API calls, escaping, formatting, page shell (sidebar/topbar), pager.
const API_BASE = window.API_BASE || "";   // set window.API_BASE before this file if the API is on another origin

async function api(path, options = {}) {
  const opts = { credentials: "include", ...options, headers: { ...(options.headers || {}) } };
  if (opts.json !== undefined) {
    opts.body = JSON.stringify(opts.json);
    opts.headers["Content-Type"] = "application/json";
    delete opts.json;
  }
  let res;
  try { res = await fetch(API_BASE + path, opts); }
  catch (e) { throw new Error("Cannot reach the server. Is the backend running?"); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (res.status === 401 && !location.pathname.endsWith("login.html")) { location.href = "login.html"; return; }
  if (!res.ok) {
    const fields = data && data.fields ? " " + Object.entries(data.fields).map(([k, v]) => `${k} ${v}`).join("; ") : "";
    const err = new Error(((data && (data.error || data.detail)) || `Request failed (${res.status})`) + fields);
    err.status = res.status; err.data = data;
    throw err;
  }
  return data;
}

// Escape anything that came from the server before putting it into innerHTML.
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const money = n => Number(n || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const int = n => Number(n || 0).toLocaleString();
const pct = n => (Number(n || 0) * 100).toFixed(1) + "%";
const when = s => s ? new Date(s.replace(" ", "T") + "Z").toLocaleString() : "";
const riskBadge = l => `<span class="badge-risk risk-${esc(l)}">${esc(l)}</span>`;
const statusBadge = s => `<span class="badge-risk status-${esc(s)}">${esc(String(s).replace("_", " "))}</span>`;
const debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const RISK_COLORS = { High: "#c62828", Medium: "#e69500", Low: "#2e9e55" };

function showAlert(el, message, type = "danger") {
  el.innerHTML = `<div class="alert alert-${type} py-2 mb-3" role="alert">${esc(message)}</div>`;
}

const NAV = [
  ["dashboard", "dashboard.html", "bi-speedometer2", "Dashboard"],
  ["analyze", "analyze.html", "bi-search", "Analyze transaction"],
  ["transactions", "transactions.html", "bi-list-ul", "Transactions"],
  ["alerts", "alerts.html", "bi-bell", "Alerts"],
  ["reports", "reports.html", "bi-graph-up", "Reports"],
];

async function initShell(active, title) {
  const me = await api("/api/auth/me");
  if (!me) return null;
  document.getElementById("sidebar").innerHTML = `
    <div class="brand"><i class="bi bi-shield-check"></i><span>Fraud Alert System</span></div>
    <nav class="nav flex-column">${NAV.map(([k, href, icon, label]) =>
      `<a class="nav-link ${k === active ? "active" : ""}" href="${href}"><i class="bi ${icon}"></i>${label}</a>`).join("")}</nav>
    <div class="who"><div><i class="bi bi-person-circle"></i> ${esc(me.user.username)} <span class="text-secondary">(${esc(me.user.role)})</span></div>
    <button id="logoutBtn" class="btn btn-sm btn-outline-light mt-2 w-100">Log out</button></div>`;
  document.getElementById("topbar").innerHTML = `
    <button class="btn btn-outline-secondary btn-sm menu-btn" id="menuBtn" aria-label="Menu"><i class="bi bi-list"></i></button>
    <h1>${esc(title)}</h1>
    <span class="ms-auto badge text-bg-light border d-none d-md-inline">Educational prototype - flags for human review</span>`;
  document.getElementById("menuBtn").onclick = () => document.getElementById("sidebar").classList.toggle("open");
  document.getElementById("logoutBtn").onclick = async () => { await api("/api/auth/logout", { method: "POST" }); location.href = "login.html"; };
  return me.user;
}

function renderPager(el, page, pages, total, onPage) {
  el.innerHTML = `<div class="d-flex justify-content-between align-items-center flex-wrap gap-2">
    <small class="text-muted">${int(total)} result(s) - page ${page} of ${pages}</small>
    <div class="btn-group btn-group-sm">
      <button class="btn btn-outline-secondary" ${page <= 1 ? "disabled" : ""} data-p="${page - 1}">Previous</button>
      <button class="btn btn-outline-secondary" ${page >= pages ? "disabled" : ""} data-p="${page + 1}">Next</button>
    </div></div>`;
  el.querySelectorAll("button[data-p]").forEach(b => b.onclick = () => onPage(Number(b.dataset.p)));
}

function ruleList(rules) {
  if (!rules || !rules.length) return `<p class="text-muted mb-0">No business rules were triggered.</p>`;
  return rules.map(r => `<div class="rule-item"><strong>${esc(r.label)}</strong><div class="small text-muted">${esc(r.detail)}</div></div>`).join("");
}

function txDetailHtml(t) {
  const row = (k, v) => `<tr><th class="text-muted fw-normal" style="width:45%">${k}</th><td>${v}</td></tr>`;
  return `<div class="row g-3"><div class="col-md-6"><table class="table table-sm mb-0"><tbody>
    ${row("Transaction ID", "#" + esc(t.id))}${row("Analysed at", esc(when(t.created_at)))}${row("Type", esc(t.type))}
    ${row("Amount", money(t.amount))}${row("Step (hour)", esc(t.step))}
    ${row("Sender", esc(t.name_orig || "-"))}${row("Sender balance", `${money(t.oldbalance_org)} &rarr; ${money(t.newbalance_orig)}`)}
    ${row("Recipient", esc(t.name_dest || "-"))}${row("Recipient balance", `${money(t.oldbalance_dest)} &rarr; ${money(t.newbalance_dest)}`)}
    </tbody></table></div><div class="col-md-6">
    <div class="mb-2">Risk ${riskBadge(t.risk_level)} <strong class="ms-1">${esc(Math.round(t.risk_score))}/100</strong></div>
    <div class="small mb-1">Model probability: <strong>${pct(t.fraud_probability)}</strong> (${t.predicted_fraud ? "predicted fraud" : "not predicted fraud"})</div>
    <div class="small mb-3">Anomaly detector: <strong>${t.anomaly_flag ? "unusual" : "normal"}</strong> (score ${Number(t.anomaly_score).toFixed(2)})</div>
    <h6>Rules triggered</h6>${ruleList(t.rules_triggered)}
    <div class="disclaimer mt-3">A model prediction or high score is not confirmed fraud. Review before any action.</div></div></div>`;
}
