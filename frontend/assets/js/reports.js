(async function () {
  await initShell("reports", "Reports and analytics");
  const $ = id => document.getElementById(id);
  const charts = {};
  $("exportAll").href = API_BASE + "/api/transactions/export";
  $("exportHigh").href = API_BASE + "/api/transactions/export?risk_level=High";

  function draw(id, config) { if (charts[id]) charts[id].destroy(); charts[id] = new Chart($(id), config); }
  const stackOpts = { maintainAspectRatio: false, scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } } } };

  async function load() {
    try {
      const d = await api("/api/dashboard?days=" + $("days").value);
      $("msg").innerHTML = "";
      const series = rows => [
        { label: "Low", data: rows.map(x => x.transactions - x.high - x.medium), backgroundColor: RISK_COLORS.Low },
        { label: "Medium", data: rows.map(x => x.medium), backgroundColor: RISK_COLORS.Medium },
        { label: "High", data: rows.map(x => x.high), backgroundColor: RISK_COLORS.High }];
      draw("daily", { type: "bar", data: { labels: d.daily.map(x => x.day.slice(5)), datasets: series(d.daily) }, options: stackOpts });
      draw("monthly", { type: "bar", data: { labels: d.monthly.map(x => x.month), datasets: series(d.monthly) }, options: stackOpts });
      draw("types", { type: "bar", data: { labels: d.by_type.map(x => x.type), datasets: series(d.by_type) }, options: stackOpts });
      const r = d.risk_distribution;
      draw("risk", { type: "doughnut", data: { labels: ["Low", "Medium", "High"], datasets: [{ data: [r.Low, r.Medium, r.High], backgroundColor: [RISK_COLORS.Low, RISK_COLORS.Medium, RISK_COLORS.High] }] },
        options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } } });
      $("typeRows").innerHTML = d.by_type.length ? d.by_type.map(x => `<tr><td>${esc(x.type)}</td><td class="text-end">${int(x.transactions)}</td>
        <td class="text-end">${int(x.medium)}</td><td class="text-end">${int(x.high)}</td><td class="text-end">${money(x.total_amount)}</td></tr>`).join("")
        : `<tr><td colspan="5" class="text-center text-muted py-4">No data yet</td></tr>`;
    } catch (e) { showAlert($("msg"), e.message); }
  }
  $("days").addEventListener("change", load);
  load();
})();
