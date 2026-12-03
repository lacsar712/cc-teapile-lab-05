/* 渥堆发酵仓 · 发酵终点 */
(function () {
  const api = "/api/judges";
  const title = "发酵终点";
  async function showEndpointDetail(pile) {
    const out = await TP.get("/api/judges/" + encodeURIComponent(pile) + "/detail");
    const box = document.getElementById("endpoint-detail");
    if (!box) return out;
    const light = out.refusal_zh ? `<span class="chip warn">${out.refusal_zh}</span>`
      : `<span class="chip ok">水分已测</span>`;
    box.innerHTML = `<p>${light}</p><p class="muted">水分测态：${out.moisture_status || "未测"} · ` +
      `已测集合 ${out.measured_ids.length} 条 · 同批终点 ${out.endpoint_count} 条` +
      (out.duplicate_endpoint ? ' <span class="chip warn">同批终点重复</span>' : "") + "</p>";
    return out;
  }
  async function refresh() {
    const rows = await TP.get(api);
    TP.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await TP.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  function bind() {
    TP.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TP.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await TP.post(api, body);
        TP.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) {
        TP.flash(ex, true);
        const pile = document.getElementById("action-form").pile_no.value.trim();
        if (pile) await showEndpointDetail(pile).catch(() => {});
        await refresh().catch(() => {});
      }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const pile = document.getElementById("cross-pile").value.trim();
        const out = await TP.get("/api/gate/snapshot?pile_no=" + encodeURIComponent(pile));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        await showEndpointDetail(pile);
        const readyBox = document.getElementById("readiness-box");
        if (readyBox) TP.renderReadiness(readyBox, out.readiness);
      } catch (ex) {
        TP.flash(ex, true);
      }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TP.boot(title);
        await refresh();
      } catch (e) {
        TP.flash(e, true);
      }
    }, 50);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
