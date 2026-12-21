(async function () {
  const user = await initShell("analyze", "Analyze transaction");
  const $ = id => document.getElementById(id);
  const FIELDS = ["type", "amount", "nameOrig", "nameDest", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest", "step"];
  const canWrite = user && ["admin", "analyst"].includes(user.role);
  if (!canWrite) {
    showAlert($("msg"), "Your role is read-only and cannot analyze new transactions.", "warning");
    $("analyzeBtn").disabled = true; $("batchBtn").disabled = true;
  }

  const fill = v => FIELDS.forEach(f => { if (f in v) $(f).value = v[f]; });
  $("fillSuspicious").onclick = () => fill({ type: "TRANSFER", amount: 450000, nameOrig: "C100000042", nameDest: "C200000077", oldbalanceOrg: 450000, newbalanceOrig: 0, oldbalanceDest: 0, newbalanceDest: 0, step: 3 });
  $("fillNormal").onclick = () => fill({ type: "PAYMENT", amount: 85.5, nameOrig: "C100000099", nameDest: "M200000010", oldbalanceOrg: 2400, newbalanceOrig: 2314.5, oldbalanceDest: 0, newbalanceDest: 0, step: 14 });

  function resultHtml(r) {
    const color = RISK_COLORS[r.risk_level];
    const c = r.components;
    return `<div class="d-flex align-items-center gap-3 mb-3">
        <div class="score-big" style="color:${color}">${Math.round(r.risk_score)}</div>
        <div><div>${riskBadge(r.risk_level)} risk</div><div class="small text-muted">prioritisation score, 0-100</div></div></div>
      <div class="gauge mb-3"><div style="width:${r.risk_score}%;background:${color}"></div></div>
      <div class="row g-2 mb-3 small">
        <div class="col-6"><div class="border rounded p-2"><div class="text-muted">Model probability</div><strong>${pct(r.fraud_probability)}</strong>
          <div>${r.predicted_fraud ? '<span class="text-danger">Predicted fraud (needs review)</span>' : "Not predicted fraud"}</div></div></div>
        <div class="col-6"><div class="border rounded p-2"><div class="text-muted">Anomaly detector</div><strong>${r.anomaly_flag ? "Unusual pattern" : "Looks normal"}</strong>
          <div>score ${r.anomaly_score.toFixed(2)} - unusual is not the same as fraud</div></div></div></div>
      <div class="small text-muted mb-3">Score build-up: model ${c.model_points.toFixed(1)} + anomaly ${c.anomaly_points.toFixed(1)} + rules ${c.rule_points.toFixed(1)}</div>
      <h6>Rules triggered</h6>${ruleList(r.rules_triggered)}
      <div class="disclaimer mt-3">${esc(r.disclaimer)}</div>
      ${r.alert_id ? `<a class="btn btn-sm btn-outline-primary mt-3" href="alerts.html">An alert was created - open alerts</a>` : ""}`;
  }

  $("txForm").addEventListener("submit", async e => {
    e.preventDefault();
    const body = {};
    FIELDS.forEach(f => { const v = $(f).value.trim(); if (v !== "") body[f] = v; });
    ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest", "step"].forEach(f => { if (f in body) body[f] = Number(body[f]); });
    const btn = $("analyzeBtn"); btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Analyzing...';
    $("msg").innerHTML = "";
    try { $("result").innerHTML = resultHtml(await api("/api/predict", { method: "POST", json: body })); }
    catch (err) { showAlert($("msg"), err.message); }
    finally { btn.disabled = !canWrite; btn.innerHTML = '<i class="bi bi-search"></i> Analyze'; }
  });

  $("batchBtn").onclick = async () => {
    const f = $("csvFile").files[0], box = $("batchMsg");
    box.innerHTML = ""; $("batchResult").innerHTML = "";
    if (!f) return showAlert(box, "Choose a .csv file first.");
    const fd = new FormData(); fd.append("file", f);
    $("batchBtn").disabled = true;
    try {
      const r = await api("/api/predict/batch", { method: "POST", body: fd });
      const s = r.risk_summary;
      $("batchResult").innerHTML = `<div class="alert alert-success">Analysed <strong>${int(r.analyzed)}</strong> rows
        (${int(r.invalid_rows)} invalid). High: <strong>${s.High}</strong>, Medium: <strong>${s.Medium}</strong>, Low: <strong>${s.Low}</strong>.</div>
        ${r.row_errors.length ? `<details class="mb-3"><summary>${r.row_errors.length} row error(s)</summary><ul class="small">${r.row_errors.map(e => `<li>Row ${e.row}: ${esc(Object.entries(e.errors).map(([k, v]) => k + " " + v).join("; "))}</li>`).join("")}</ul></details>` : ""}
        <div class="table-responsive"><table class="table table-sm"><thead><tr><th>Row</th><th>Type</th><th class="text-end">Amount</th><th>Score</th><th>Risk</th><th>Rules</th></tr></thead><tbody>
        ${r.results.map(x => `<tr><td>${x.row}</td><td>${esc(x.type)}</td><td class="text-end">${money(x.amount)}</td><td>${Math.round(x.risk_score)}</td><td>${riskBadge(x.risk_level)}</td><td class="small">${esc(x.rules.join(", "))}</td></tr>`).join("")}</tbody></table></div>
        ${r.analyzed > r.results.length ? `<p class="small text-muted">Showing the first ${r.results.length}. All rows are saved under Transactions.</p>` : ""}`;
    } catch (err) { showAlert(box, err.message + (err.data && err.data.missing ? " Missing: " + err.data.missing.join(", ") : "")); }
    finally { $("batchBtn").disabled = !canWrite; }
  };
})();
