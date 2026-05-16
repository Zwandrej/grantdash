const els = {
  q: document.getElementById("q"),
  searchBtn: document.getElementById("searchBtn"),
  srcFFG: document.getElementById("srcFFG"),
  srcEU: document.getElementById("srcEU"),
  srcFWF: document.getElementById("srcFWF"),
  srcVW: document.getElementById("srcVW"),
  srcThyssen: document.getElementById("srcThyssen"),
  status: document.getElementById("status"),
  pageSize: document.getElementById("pageSize"),
  refreshPages: document.getElementById("refreshPages"),
  refreshBtn: document.getElementById("refreshBtn"),
  refreshStatus: document.getElementById("refreshStatus"),
  cv: document.getElementById("cv"),
  aiProvider: document.getElementById("aiProvider"),
  explain: document.getElementById("explain"),
  matchBtn: document.getElementById("matchBtn"),
  matchStatus: document.getElementById("matchStatus"),
  results: document.getElementById("results"),
  count: document.getElementById("count"),
  loadMoreBtn: document.getElementById("loadMoreBtn"),
};

const state = {
  lastQueryKey: "",
  total: 0,
  shown: 0,
  items: [],
};

function selectedSources() {
  const src = [];
  if (els.srcFFG.checked) src.push("ffg");
  if (els.srcEU.checked) src.push("eu");
  if (els.srcFWF.checked) src.push("fwf");
  if (els.srcVW.checked) src.push("vw");
  if (els.srcThyssen.checked) src.push("thyssen");
  return src;
}

function sourceLabel(src) {
  switch (src) {
    case "ffg":
      return "FFG";
    case "eu":
      return "EU";
    case "fwf":
      return "FWF";
    case "vw":
      return "VW";
    case "thyssen":
      return "Thyssen";
    default:
      return src;
  }
}

function pageSize() {
  const n = Number.parseInt(els.pageSize.value, 10);
  if (Number.isFinite(n) && n >= 1 && n <= 100) return n;
  return 50;
}

function refreshMaxPages() {
  const n = Number.parseInt(els.refreshPages.value, 10);
  if (Number.isFinite(n) && n >= 0) return n;
  return 3;
}

function renderRefreshStatus({ sources, sourcesStatus }) {
  if (!sources || sources.length === 0) {
    els.refreshStatus.style.display = "none";
    els.refreshStatus.innerHTML = "";
    return;
  }

  els.refreshStatus.style.display = "grid";
  const rows = [];
  for (const s of sources) {
    const st = sourcesStatus?.[s] ?? { status: "queued" };
    const status = st.status ?? "queued";
    const isError = status === "error";
    const pct = status === "done" || status === "error" ? 100 : status === "running" ? 60 : 10;
    const meta =
      status === "done"
        ? `${st.fetched ?? 0} fetched / ${st.upserted ?? 0} upserted`
        : status === "error"
        ? `${st.error ?? "error"}`
        : status;

    rows.push(`
      <div class="rsRow">
        <div class="rsLabel">${sourceLabel(s)}</div>
        <div class="rsBar"><div class="rsBarFill ${isError ? "error" : ""}" style="width:${pct}%"></div></div>
        <div class="rsMeta">${escapeHtml(String(meta))}</div>
      </div>
    `);
  }
  els.refreshStatus.innerHTML = rows.join("");
}

function money(n) {
  if (n === null || n === undefined) return "";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);
  } catch {
    return `${n} EUR`;
  }
}

function escapeHtml(s) {
  return (s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function escapeHtmlWithBreaks(s) {
  return escapeHtml(s).replaceAll("\n", "<br/>");
}

function card(item) {
  const badgeClass = item.status ? `badge ${item.status}` : "badge";
  const badgeText = item.status ?? "unknown";
  const deadline = item.deadline_text ?? item.deadline_on ?? "";
  const maxFunding = item.max_funding_eur != null ? money(item.max_funding_eur) : "";
  const score = typeof item.score === "number" ? `Match ${(item.score * 100).toFixed(1)}%` : "";
  const reason = item.reason ? `<div class="summary">${escapeHtmlWithBreaks(item.reason)}</div>` : "";

  return `
    <div class="card">
      <div class="cardTop">
        <h3 class="title">${escapeHtml(item.title)}</h3>
        <span class="${badgeClass}">${escapeHtml(badgeText)}</span>
      </div>
      ${score ? `<div class="summary">${escapeHtml(score)}</div>` : ""}
      ${item.summary ? `<div class="summary">${escapeHtml(item.summary)}</div>` : ""}
      ${reason}
      <div class="kv">
        <div class="k">Source</div><div class="v">${escapeHtml(item.source ?? "")}</div>
        <div class="k">Deadline</div><div class="v">${escapeHtml(deadline)}</div>
        <div class="k">Funder</div><div class="v">${escapeHtml(item.funder ?? "")}</div>
        <div class="k">Programme</div><div class="v">${escapeHtml(item.programme ?? "")}</div>
        <div class="k">Max</div><div class="v">${escapeHtml(maxFunding)}</div>
      </div>
      ${item.url ? `<a class="link" href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer">Open call →</a>` : ""}
    </div>
  `;
}

function queryKey() {
  const q = els.q.value.trim();
  const src = selectedSources();
  const status = els.status.value;
  const limit = pageSize();
  return JSON.stringify({ q, src, status, limit });
}

async function fetchPage({ offset, append }) {
  const q = els.q.value.trim();
  const src = selectedSources();
  const status = els.status.value;
  const limit = pageSize();

  const params = new URLSearchParams();
  if (q) params.set("q", q);
  for (const s of src) params.append("source", s);
  if (status) params.set("status", status);
  params.set("limit", String(limit));
  params.set("offset", String(offset));

  if (!append) {
    els.searchBtn.disabled = true;
    els.searchBtn.textContent = "Searching…";
  } else {
    els.loadMoreBtn.disabled = true;
    els.loadMoreBtn.textContent = "Loading…";
  }

  try {
    const res = await fetch(`/api/search?${params.toString()}`, { headers: { Accept: "application/json" } });
    const data = await res.json();
    const items = data.items ?? [];

    if (!append) {
      state.items = items;
      state.shown = items.length;
    } else {
      state.items = state.items.concat(items);
      state.shown = state.items.length;
    }

    state.total = data.total ?? state.shown;
    els.count.textContent = `Showing ${state.shown} of ${state.total}`;
    els.results.innerHTML = state.items.map(card).join("");

    const canLoadMore = state.shown < state.total;
    els.loadMoreBtn.style.display = canLoadMore ? "inline-flex" : "none";
  } finally {
    if (!append) {
      els.searchBtn.disabled = false;
      els.searchBtn.textContent = "Search";
    } else {
      els.loadMoreBtn.disabled = false;
      els.loadMoreBtn.textContent = "Load more";
    }
  }
}

async function search() {
  state.lastQueryKey = queryKey();
  state.total = 0;
  state.shown = 0;
  state.items = [];
  els.loadMoreBtn.style.display = "none";
  await fetchPage({ offset: 0, append: false });
}

async function loadMore() {
  const currentKey = queryKey();
  if (currentKey !== state.lastQueryKey) {
    // Query changed since last search; restart cleanly.
    await search();
    return;
  }
  await fetchPage({ offset: state.shown, append: true });
}

async function refreshDb() {
  const sources = selectedSources();
  if (sources.length === 0) return;

  els.refreshBtn.disabled = true;
  const original = els.refreshBtn.textContent;
  els.refreshBtn.textContent = "Updating…";
  renderRefreshStatus({ sources, sourcesStatus: Object.fromEntries(sources.map((s) => [s, { status: "queued" }])) });

  try {
    const res = await fetch("/api/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ sources, max_pages: refreshMaxPages() }),
    });
    const startPayload = await res.json();
    const { job_id } = startPayload;
    if (!job_id) throw new Error("No job_id");

    // Poll status until done.
    for (;;) {
      await new Promise((r) => setTimeout(r, 750));
      const stRes = await fetch(`/api/refresh/status?id=${encodeURIComponent(job_id)}`, {
        headers: { Accept: "application/json" },
      });
      const st = await stRes.json();
      const fallbackSourcesStatus = Object.fromEntries(
        sources.map((s) => [
          s,
          st.status === "done"
            ? { status: "done" }
            : st.status === "error"
            ? { status: "error", error: st.error || "error" }
            : { status: "running" },
        ])
      );
      renderRefreshStatus({ sources, sourcesStatus: st.sources_status || fallbackSourcesStatus });
      if (st.status === "done") break;
      if (st.status === "error") throw new Error(st.error || "refresh_failed");
    }

    await search();
  } finally {
    els.refreshBtn.disabled = false;
    els.refreshBtn.textContent = original;
  }
}

async function matchCv() {
  const cvText = (els.cv.value || "").trim();
  if (!cvText) return;
  const sources = selectedSources();

  els.matchBtn.disabled = true;
  const original = els.matchBtn.textContent;
  els.matchBtn.textContent = "Matching…";
  els.matchStatus.style.display = "inline";
  els.matchStatus.textContent = "Calling AI…";

  try {
    // Persist CV locally for convenience.
    try {
      localStorage.setItem("grantdash_cv", cvText);
    } catch {}

    const res = await fetch("/api/match", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        cv_text: cvText,
        sources,
        status: els.status.value || null,
        top_k: 25,
        candidates_limit: 800,
        explain: !!els.explain.checked,
        explain_top_k: 5,
        provider: els.aiProvider?.value || "",
      }),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.detail || data.error);
    const items = data.items ?? [];
    const providerLabel = data.provider ? ` (${data.provider})` : "";
    els.count.textContent = `AI matches: ${items.length}`;
    els.results.innerHTML = items.map(card).join("");
    els.loadMoreBtn.style.display = "none";
    els.matchStatus.textContent = `Done${providerLabel}.`;
  } finally {
    els.matchBtn.disabled = false;
    els.matchBtn.textContent = original;
    setTimeout(() => {
      els.matchStatus.style.display = "none";
    }, 1500);
  }
}

els.searchBtn.addEventListener("click", search);
els.q.addEventListener("keydown", (e) => {
  if (e.key === "Enter") search();
});
els.srcFFG.addEventListener("change", search);
els.srcEU.addEventListener("change", search);
els.srcFWF.addEventListener("change", search);
els.srcVW.addEventListener("change", search);
els.srcThyssen.addEventListener("change", search);
els.status.addEventListener("change", search);
els.pageSize.addEventListener("change", search);
els.loadMoreBtn.addEventListener("click", loadMore);
els.refreshBtn.addEventListener("click", refreshDb);
els.matchBtn.addEventListener("click", matchCv);

// Restore CV from localStorage
try {
  const saved = localStorage.getItem("grantdash_cv");
  if (saved && !els.cv.value) els.cv.value = saved;
} catch {}

search();
