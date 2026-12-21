(async function () {
  await initShell("transactions", "Transaction history");
  const $ = id => document.getElementById(id);
  const state = { page: 1, sort: "created_at", order: "desc" };
  const modal = new bootstrap.Modal($("detailModal"));

  function query(extra = {}) {
    const p = new URLSearchParams({ ...extra });
    [["q", "q"], ["risk_level", "risk"], ["type", "ttype"], ["date_from", "from"], ["date_to", "to"]]
      .forEach(([k, id]) => { if ($(id).value) p.set(k, $(id).value); });
    return p.toString();
  }

  async function load() {
    try {
      const d = await api("/api/transactions?" + query({ page: state.page, per_page: 15, sort: state.sort, order: state.order }));
      $("msg").innerHTML = "";
      $("rows").innerHTML = d.items.length ? d.items.map(t => `<tr style="cursor:pointer" data-id="${t.id}" tabindex="0">
        <td>#${t.id}</td><td>${esc(when(t.created_at))}</td><td>${esc(t.type)}</td><td class="text-end">${money(t.amount)}</td>
        <td>${pct(t.fraud_probability)} ${t.predicted_fraud ? '<i class="bi bi-flag-fill text-danger" title="Predicted fraud"></i>' : ""}</td>
        <td>${Math.round(t.risk_score)}</td><td>${riskBadge(t.risk_level)}</td></tr>`).join("")
        : `<tr><td colspan="7" class="text-center text-muted py-4">No transactions match your filters</td></tr>`;
      renderPager($("pager"), d.page, d.pages, d.total, p => { state.page = p; load(); });
      $("exportLink").href = API_BASE + "/api/transactions/export?" + query();
    } catch (e) { showAlert($("msg"), e.message); }
  }

  async function open(id) {
    try {
      const d = await api("/api/transactions/" + id);
      $("detailBody").innerHTML = txDetailHtml(d.transaction);
      modal.show();
    } catch (e) { showAlert($("msg"), e.message); }
  }
  $("rows").addEventListener("click", e => { const tr = e.target.closest("tr[data-id]"); if (tr) open(tr.dataset.id); });
  $("rows").addEventListener("keydown", e => { if (e.key === "Enter") { const tr = e.target.closest("tr[data-id]"); if (tr) open(tr.dataset.id); } });
  document.querySelectorAll("th.sortable").forEach(th => th.onclick = () => {
    const s = th.dataset.sort;
    state.order = state.sort === s && state.order === "desc" ? "asc" : "desc"; state.sort = s; state.page = 1; load();
  });
  const reload = () => { state.page = 1; load(); };
  $("q").addEventListener("input", debounce(reload));
  ["risk", "ttype", "from", "to"].forEach(id => $(id).addEventListener("change", reload));
  load();
})();
