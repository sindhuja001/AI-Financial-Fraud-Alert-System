(async function () {
  const user = await initShell("alerts", "Alerts management");
  const canReview = user && ["admin", "analyst"].includes(user.role);
  const $ = id => document.getElementById(id);
  const state = { page: 1 };
  const modal = new bootstrap.Modal($("alertModal"));

  async function setStatus(id, status) {
    try { await api("/api/alerts/" + id, { method: "PATCH", json: { status } }); modal.hide(); load(); }
    catch (e) { showAlert($("msg"), e.message); }
  }

  async function load() {
    const p = new URLSearchParams({ page: state.page, per_page: 15 });
    if ($("severity").value) p.set("severity", $("severity").value);
    if ($("status").value) p.set("status", $("status").value);
    try {
      const d = await api("/api/alerts?" + p);
      $("msg").innerHTML = "";
      $("rows").innerHTML = d.items.length ? d.items.map(a => `<tr>
        <td>${esc(when(a.created_at))}</td><td>${riskBadge(a.severity)}</td><td>${esc(a.type)}</td>
        <td class="text-end">${money(a.amount)}</td><td class="small" style="max-width:340px">${esc(a.reason)}</td>
        <td>${statusBadge(a.status)}</td>
        <td class="text-nowrap"><button class="btn btn-sm btn-outline-primary" data-view="${a.id}">Details</button>
        ${canReview && a.status === "open" ? `<button class="btn btn-sm btn-success ms-1" data-review="${a.id}">Mark reviewed</button>` : ""}</td></tr>`).join("")
        : `<tr><td colspan="7" class="text-center text-muted py-4">No alerts match these filters</td></tr>`;
      renderPager($("pager"), d.page, d.pages, d.total, n => { state.page = n; load(); });
    } catch (e) { showAlert($("msg"), e.message); }
  }

  $("rows").addEventListener("click", async e => {
    const v = e.target.closest("[data-view]"), r = e.target.closest("[data-review]");
    if (r) return setStatus(r.dataset.review, "reviewed");
    if (!v) return;
    try {
      const d = await api("/api/alerts/" + v.dataset.view);
      $("alertBody").innerHTML = `<div class="mb-3">${riskBadge(d.alert.severity)} ${statusBadge(d.alert.status)}
        <p class="mt-2 mb-0">${esc(d.alert.reason)}</p></div>${txDetailHtml(d.transaction)}`;
      $("alertFooter").innerHTML = canReview ? `
        <button class="btn btn-success" data-s="reviewed">Mark reviewed</button>
        <button class="btn btn-outline-secondary" data-s="false_positive">False positive</button>
        <button class="btn btn-outline-primary" data-s="open">Re-open</button>` : "";
      $("alertFooter").querySelectorAll("[data-s]").forEach(b => b.onclick = () => setStatus(d.alert.id, b.dataset.s));
      modal.show();
    } catch (err) { showAlert($("msg"), err.message); }
  });
  ["severity", "status"].forEach(id => $(id).addEventListener("change", () => { state.page = 1; load(); }));
  load();
})();
