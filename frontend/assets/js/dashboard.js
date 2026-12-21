(async function () {
  await initShell("dashboard", "Dashboard");
  const msg = document.getElementById("msg");
  try {
    const d = await api("/api/dashboard?days=30");
    const t = d.totals, r = d.risk_distribution;
    const kpi = (label, value, cls = "") => `<div class="col-6 col-md-4 col-xl"><div class="card kpi ${cls}"><div class="label">${label}</div><div class="value">${int(value)}</div></div></div>`;
    document.getElementById("kpis").innerHTML =
      kpi("Transactions analysed", t.transactions) + kpi("Low risk", r.Low, "low") + kpi("Medium risk", r.Medium, "med") +
      kpi("High risk", r.High, "high") + kpi("Predicted fraud", t.fraud_predictions) + kpi("Open alerts", t.alerts_open, "high");

    if (!t.transactions) showAlert(msg, "No transactions yet. Use 'Analyze transaction' to add some.", "info");

    new Chart(document.getElementById("activityChart"), {
      type: "bar",
      data: {
        labels: d.daily.map(x => x.day.slice(5)),
        datasets: [
          { label: "All transactions", data: d.daily.map(x => x.transactions), backgroundColor: "#bcd0ff", order: 2 },
          { label: "High risk", data: d.daily.map(x => x.high), type: "line", borderColor: RISK_COLORS.High, backgroundColor: RISK_COLORS.High, tension: .3, order: 1 },
        ],
      },
      options: { maintainAspectRatio: false, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
    new Chart(document.getElementById("riskChart"), {
      type: "doughnut",
      data: { labels: ["Low", "Medium", "High"], datasets: [{ data: [r.Low, r.Medium, r.High], backgroundColor: [RISK_COLORS.Low, RISK_COLORS.Medium, RISK_COLORS.High] }] },
      options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
    });

    document.getElementById("recent").innerHTML = d.recent_alerts.length ? d.recent_alerts.map(a => `<tr>
      <td>${esc(when(a.created_at))}</td><td>${riskBadge(a.severity)}</td><td>${esc(a.type)}</td>
      <td class="text-end">${money(a.amount)}</td><td class="small">${esc(a.reason)}</td><td>${statusBadge(a.status)}</td></tr>`).join("")
      : `<tr><td colspan="6" class="text-center text-muted py-4">No alerts yet</td></tr>`;
  } catch (e) { showAlert(msg, e.message); }
})();
