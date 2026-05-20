/* ═══════════════════════════════════════════════════
   GAMERS REPUBLIC — main.js
   Clean, modular JS for search, ML recs, animations
═══════════════════════════════════════════════════ */

document.addEventListener("DOMContentLoaded", () => {

  // ── DOM refs ─────────────────────────────────────
  const input          = document.getElementById("gameInput");
  const suggestionsEl  = document.getElementById("suggestions");
  const gameInfoEl     = document.getElementById("gameInfo");
  const recsWrap       = document.getElementById("recsWrap");
  const recsEl         = document.getElementById("recommendations");
  const recsTitle      = document.getElementById("recommendationTitle");
  const recsBadge      = document.getElementById("recsBadge");
  const searchBtn      = document.getElementById("searchBtn");

  if (!input) return; // not on discover page

  let latestSugs = [];
  let debounce   = null;

  // ── Suggestions ───────────────────────────────────
  function hideSugs() {
    suggestionsEl.style.display = "none";
    suggestionsEl.innerHTML = "";
  }

  function showSugs(list) {
    suggestionsEl.innerHTML = "";
    if (!list?.length) { hideSugs(); return; }

    list.forEach(item => {
      const li = document.createElement("li");
      li.className = "suggest-item";
      li.textContent = item.Title;
      li.dataset.id = item.id;
      li.addEventListener("click", () => {
        input.value = item.Title;
        hideSugs();
        loadGame(item.id);
      });
      suggestionsEl.appendChild(li);
    });
    suggestionsEl.style.display = "block";
  }

  input.addEventListener("input", () => {
    clearTimeout(debounce);
    const q = input.value.trim();
    if (!q) { hideSugs(); return; }

    debounce = setTimeout(async () => {
      try {
        const res  = await fetch(`/api/suggest?q=${encodeURIComponent(q)}`);
        const data = await res.json();
        latestSugs = data;
        showSugs(data);
      } catch { hideSugs(); }
    }, 150);
  });

  // ── Search on Enter / button ──────────────────────
  async function doSearch() {
    const q = input.value.trim();
    if (!q) return;
    hideSugs();

    try {
      const res  = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
      const data = await res.json();
      if (data.id) { loadGame(data.id); return; }
    } catch {}

    if (latestSugs.length) { loadGame(latestSugs[0].id); return; }
    renderNotFound();
  }

  input.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); doSearch(); } });
  searchBtn?.addEventListener("click", doSearch);

  // ── Load game ─────────────────────────────────────
  async function loadGame(id) {
    renderSkeleton();
    try {
      const res  = await fetch(`/api/game/${id}`);
      const data = await res.json();
      if (!res.ok || data.error) { renderNotFound(); return; }
      renderGame(data);
    } catch { renderNotFound(); }
  }

  // ── Skeleton loader ───────────────────────────────
  function renderSkeleton() {
    gameInfoEl.innerHTML = `
      <div class="game-card">
        <div class="skeleton" style="height:28px;width:55%;margin-bottom:10px"></div>
        <div class="skeleton" style="height:14px;width:30%;margin-bottom:18px"></div>
        <div class="skeleton" style="height:80px;margin-bottom:14px"></div>
        <div style="display:flex;gap:8px">
          <div class="skeleton" style="height:38px;width:120px;border-radius:8px"></div>
          <div class="skeleton" style="height:38px;width:120px;border-radius:8px"></div>
        </div>
      </div>`;
    recsWrap.style.display = "none";
  }

  // ── Render game card ──────────────────────────────
  function renderGame(d) {
    const tags   = parseTags(d["Popular Tags"]).slice(0, 7);
    const tagHtml = tags.map((t,i) =>
      `<span class="badge${i >= 4 ? " purple" : ""}">${t}</span>`
    ).join("");

    gameInfoEl.innerHTML = `
      <div class="game-card">
        <div class="game-card-header">
          <div>
            <h2 class="game-title">${esc(d.Title)}</h2>
            <div class="game-meta">${esc(d.Developer || "")}${d["Release Date"] ? " &nbsp;·&nbsp; " + esc(d["Release Date"]) : ""}</div>
          </div>
        </div>
        <div class="tags-row">${tagHtml}</div>
        <p class="game-desc">${esc(d["Game Description"] || "").slice(0, 420)}${(d["Game Description"]||"").length > 420 ? "…" : ""}</p>
        <div class="game-actions">
          ${d.Link ? `<a class="btn-steam" href="${esc(d.Link)}" target="_blank" rel="noopener">🎮 Open on Steam</a>` : ""}
          <a class="btn-insights" href="/insights/${d.id}">📊 View Insights</a>
        </div>
      </div>`;

    renderRecs(d.recommendations || [], d.ml_powered);
  }

  // ── Render recommendations ────────────────────────
  function renderRecs(recs, mlPowered) {
    recsEl.innerHTML = "";
    if (!recs.length) { recsWrap.style.display = "none"; return; }

    recsTitle.textContent = "Similar Games";
    recsBadge.textContent = mlPowered ? "⚡ ML Powered" : "Tag Match";
    recsBadge.style.background  = mlPowered ? "rgba(0,255,170,0.1)" : "rgba(200,160,50,0.1)";
    recsBadge.style.borderColor = mlPowered ? "rgba(0,255,170,0.25)" : "rgba(200,160,50,0.25)";
    recsBadge.style.color       = mlPowered ? "#00ffaa" : "#ccaa44";

    recs.forEach(r => {
      const tags    = parseTags(r["Popular Tags"]).slice(0, 3);
      const tagHtml = tags.map(t => `<span class="badge">${t}</span>`).join("");
      const sim     = r.similarity || 0;
      const simPct  = Math.round(sim * 100);

      const card = document.createElement("div");
      card.className = "rec-card";
      card.innerHTML = `
        <div class="rec-title">${esc(r.Title)}</div>
        <div class="rec-meta">${esc(r.Developer || "")}</div>
        <div class="tags-row" style="margin-bottom:6px">${tagHtml}</div>
        ${mlPowered && simPct > 0 ? `
          <div class="sim-bar-wrap">
            <span class="sim-label">Match</span>
            <div class="sim-bar"><div class="sim-fill" style="width:${simPct}%"></div></div>
            <span class="sim-pct">${simPct}%</span>
          </div>` : ""}
        <div class="rec-actions">
          ${r.Link ? `<a class="btn-sm steam" href="${esc(r.Link)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Steam</a>` : ""}
          <a class="btn-sm insights" href="/insights/${r.id}" onclick="event.stopPropagation()">Insights</a>
        </div>`;

      card.addEventListener("click", () => {
        input.value = r.Title;
        loadGame(r.id);
        window.scrollTo({ top: 0, behavior: "smooth" });
      });

      recsEl.appendChild(card);
    });

    recsWrap.style.display = "block";

    // Animate similarity bars in on next frame
    requestAnimationFrame(() => {
      document.querySelectorAll(".sim-fill").forEach(el => {
        const target = el.style.width;
        el.style.width = "0";
        requestAnimationFrame(() => { el.style.width = target; });
      });
    });
  }

  // ── Not found ──────────────────────────────────────
  function renderNotFound() {
    gameInfoEl.innerHTML = `
      <div class="not-found">
        <div class="nf-icon">🔍</div>
        <p>No game found — try a different title</p>
      </div>`;
    recsWrap.style.display = "none";
  }

  // ── Helpers ───────────────────────────────────────
  function parseTags(raw) {
    return String(raw || "").split(",").map(t => t.trim()).filter(Boolean);
  }

  function esc(str) {
    return String(str).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
  }

  // Close suggestions on outside click
  document.addEventListener("click", e => {
    if (!suggestionsEl?.contains(e.target) && e.target !== input) hideSugs();
  });

  // ── Keyboard nav in suggestions ───────────────────
  let activeIdx = -1;
  input.addEventListener("keydown", e => {
    const items = suggestionsEl.querySelectorAll(".suggest-item");
    if (!items.length) return;

    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeIdx = Math.min(activeIdx + 1, items.length - 1);
      items.forEach((el,i) => el.classList.toggle("active", i === activeIdx));
      items[activeIdx]?.scrollIntoView({ block:"nearest" });
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeIdx = Math.max(activeIdx - 1, -1);
      items.forEach((el,i) => el.classList.toggle("active", i === activeIdx));
    } else if (e.key === "Tab" && activeIdx >= 0) {
      e.preventDefault();
      items[activeIdx]?.click();
    }
  });

  // Reset active index on new input
  input.addEventListener("input", () => { activeIdx = -1; });

  input.focus();

});
