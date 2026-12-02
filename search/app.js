// Search-as-you-type front end. Vanilla JS, no build step.
//
// Markup safety: passage_html comes from OpenSearch's highlighter with
// encoder "html" (corpus text escaped, only <mark> added), and the
// did-you-mean html is escaped server-side except for <em>. Those two strings
// are the only things inserted as HTML; everything else uses textContent.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const input = $("q"), dd = $("dd"), fuzzyBox = $("fuzzy"), results = $("results"), meta = $("meta");
  const dymEl = $("dym"), filterEl = $("filter"), filterTitle = $("filter-title"), emptyEl = $("empty");
  const DEBOUNCE_MS = 60, MIN_CHARS = 2;
  const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-US"));
  // One line saying the results came from an expanded (fuzzy) query, and why.
  function expandedLine(node, terms, minHits, short) {
    if (!terms || !terms.length) { node.hidden = true; node.replaceChildren(); return; }
    const words = terms.map((t) => "“" + t + "”").join(", ");
    node.textContent = short
      ? `Expanded to similar spellings: ${words} (under ${minHits} exact matches)`
      : `Typo tolerance expanded ${words} to similar spellings, because ${terms.length > 1 ? "they occur" : "it occurs"} in fewer than ${minHits} passages as typed. Other words were matched exactly.`;
    node.hidden = false;
  }

  const state = { key: null, keyTitle: "", options: [], active: -1, lastSuggest: null, median: 3413 };
  let debounceTimer = 0, suggestCtl = null, suggestSeq = 0, searchCtl = null, searchSeq = 0;

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  // Created here (styled by the existing .dym class) so index.html and app.css stay unchanged.
  const fallbackEl = el("p", "dym"); fallbackEl.id = "fallback"; fallbackEl.hidden = true;
  dymEl.after(fallbackEl);
  const params = () => {
    const p = new URLSearchParams();
    if (state.key) p.set("key", state.key);
    if (!fuzzyBox.checked) p.set("fuzzy", "0");
    return p;
  };

  // ---------------------------------------------------------------- suggest
  function scheduleSuggest() {
    clearTimeout(debounceTimer);
    const q = input.value.trim();
    if (q.length < MIN_CHARS) {       // empty / too short: close, cancel anything in flight
      if (suggestCtl) suggestCtl.abort();
      suggestSeq++;
      closeDropdown();
      return;
    }
    debounceTimer = setTimeout(() => fetchSuggest(q), DEBOUNCE_MS);
  }

  async function fetchSuggest(q) {
    if (suggestCtl) suggestCtl.abort();          // cancel the older request
    const ctl = (suggestCtl = new AbortController());
    const seq = ++suggestSeq;                     // and ignore it if it lands anyway
    const p = params(); p.set("q", q);
    try {
      const r = await fetch("/api/suggest?" + p, { signal: ctl.signal });
      const d = await r.json();
      if (seq !== suggestSeq || input.value.trim() !== q) return;   // stale
      state.lastSuggest = d;
      renderDropdown(d);
    } catch (e) {
      if (e.name !== "AbortError" && seq === suggestSeq) closeDropdown();
    }
  }

  function renderDropdown(d) {
    const frag = document.createDocumentFragment();
    const opts = [];
    const addOpt = (node, opt) => {
      node.id = "dd-" + opts.length;
      node.setAttribute("role", "option");
      node.setAttribute("aria-selected", "false");
      node.dataset.i = String(opts.length);
      opts.push(opt);
      frag.appendChild(node);
    };
    if (d.expanded && d.expanded.length) {
      const x = el("div", "dd-none"); expandedLine(x, d.expanded, d.fuzzy_min_hits, true); frag.appendChild(x);
    }
    if (d.did_you_mean) {
      const n = el("div", "dd-opt dd-dym");
      n.append("Did you mean ");
      const b = el("b"); b.innerHTML = d.did_you_mean.html; n.append(b, "?");
      addOpt(n, { type: "dym", text: d.did_you_mean.text });
    }
    if (d.titles.length) {
      const corrected = d.did_you_mean && d.titles.some((t) => t.via === "corrected");
      frag.appendChild(el("div", "dd-group", corrected ? `Articles · for “${d.did_you_mean.text}”` : "Articles"));
      for (const t of d.titles) {
        const n = el("div", "dd-opt");
        const line = el("div", "dd-title");
        line.appendChild(el("span", "t", t.title));
        if (t.via === "fuzzy") line.appendChild(el("span", "via", "close match"));
        n.appendChild(line);
        addOpt(n, { type: "title", key: t.key, title: t.title });
      }
    }
    if (d.passages.length) {
      frag.appendChild(el("div", "dd-group", "Passages"));
      for (const p of d.passages) {
        const n = el("div", "dd-opt dd-pass");
        const s = el("div", "snip"); s.innerHTML = p.passage_html;
        n.append(s, el("div", "src", `${p.pmcid} · p. ${p.page} · ${p.title}`));
        addOpt(n, { type: "passage", id: p.id, key: p.key, title: p.title });
      }
    }
    if (!d.titles.length && !d.passages.length) {
      frag.appendChild(el("div", "dd-none", state.key ? "No matches in this article" : "No matching titles or passages"));
    }
    const all = el("div", "dd-opt dd-all", `Search all passages for “${d.q}”` + (state.key ? " in this article" : "") + "  ↵");
    addOpt(all, { type: "all" });

    dd.replaceChildren(frag);
    state.options = opts;
    state.active = -1;
    dd.hidden = false;
    emptyEl.classList.add("under-dd");
    input.setAttribute("aria-expanded", "true");
    input.removeAttribute("aria-activedescendant");
  }

  function closeDropdown() {
    dd.hidden = true;
    emptyEl.classList.remove("under-dd");
    state.active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function setActive(i) {
    const nodes = dd.querySelectorAll('[role="option"]');
    if (!nodes.length) return;
    if (state.active >= 0 && nodes[state.active]) nodes[state.active].setAttribute("aria-selected", "false");
    state.active = (i + nodes.length) % nodes.length;
    const n = nodes[state.active];
    n.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", n.id);
    n.scrollIntoView({ block: "nearest" });
  }

  function choose(opt) {
    closeDropdown();
    if (!opt || opt.type === "all") return runSearch(input.value.trim());
    if (opt.type === "dym") { input.value = opt.text; return runSearch(opt.text); }
    if (opt.type === "title") {
      setFilter(opt.key, opt.title);
      input.value = "";
      input.placeholder = "Search within this article";
      return runSearch("");
    }
    if (opt.type === "passage") {
      setFilter(opt.key, opt.title);
      return runSearch(input.value.trim(), opt.id);
    }
  }

  // ------------------------------------------------------------ full search
  function setFilter(key, title) {
    state.key = key; state.keyTitle = title || "";
    filterTitle.textContent = state.keyTitle || key;
    filterEl.hidden = !key;
  }

  async function runSearch(q, selectId) {
    clearTimeout(debounceTimer);
    if (suggestCtl) suggestCtl.abort();
    suggestSeq++;
    closeDropdown();
    if (!q && !state.key) { results.replaceChildren(); meta.textContent = ""; dymEl.hidden = true; emptyEl.hidden = false; syncUrl(""); return; }
    if (searchCtl) searchCtl.abort();
    const ctl = (searchCtl = new AbortController());
    const seq = ++searchSeq;
    const p = params(); if (q) p.set("q", q);
    syncUrl(q);
    try {
      const r = await fetch("/api/search?" + p, { signal: ctl.signal });
      const d = await r.json();
      if (seq !== searchSeq) return;
      if (d.error) throw new Error(d.error);
      renderResults(d, selectId);
    } catch (e) {
      if (e.name === "AbortError" || seq !== searchSeq) return;
      results.replaceChildren(el("p", "error", "Search failed. Is OpenSearch running? (docker compose up -d)"));
    }
  }

  function syncUrl(q) {
    const p = params(); if (q) p.set("q", q);
    const s = p.toString();
    history.replaceState(null, "", s ? "?" + s : location.pathname);
  }

  function renderResults(d, selectId) {
    emptyEl.hidden = true;
    // did you mean
    if (d.did_you_mean) {
      dymEl.replaceChildren();
      dymEl.append("Did you mean ");
      const a = el("a"); a.href = "#"; a.innerHTML = d.did_you_mean.html;
      a.addEventListener("click", (e) => { e.preventDefault(); input.value = d.did_you_mean.text; runSearch(d.did_you_mean.text); });
      dymEl.append(a, "?");
      dymEl.hidden = false;
    } else dymEl.hidden = true;
    expandedLine(fallbackEl, d.expanded, d.fuzzy_min_hits);

    if (state.key && !state.keyTitle && d.hits[0]) setFilter(state.key, d.hits[0].title);
    const total = fmt(d.total) + (d.total_is_lower_bound ? "+" : "");
    meta.textContent = d.hits.length
      ? `${total} matching passages · query ${d.took_ms} ms in OpenSearch · ${Math.round(d.server_ms)} ms server` +
        (d.q && d.quality_weighted ? " · extraction-quality weighted" : "") + (!d.q ? " · article in reading order" : "")
      : `No passages match “${d.q}”` + (state.key ? " in this article" : "") + (d.fuzzy ? "" : " (typo tolerance is off)");

    const frag = document.createDocumentFragment();
    for (const h of d.hits) frag.appendChild(card(h, h.id === selectId));
    results.replaceChildren(frag);
    const sel = results.querySelector(".hit.selected");
    if (sel) sel.scrollIntoView({ block: "center" });
  }

  function badgeFor(qd) {
    const lines = [];
    let label = "Clean page", cls = "ok";
    const defects = (qd.ligatures || 0) + (qd.hyphen_breaks || 0);
    if (qd.page_chars != null) lines.push(`This page extracted ${fmt(qd.page_chars)} non-whitespace characters (corpus median ${fmt(state.median)}).`);
    else lines.push("No extraction data for this page.");
    if (qd.level === "poor") {
      cls = "poor";
      if (qd.page_chars != null && qd.page_chars < 200) { label = `Poor extraction · ${fmt(qd.page_chars)} chars`; lines.push("Almost nothing on this page came out as text. It is usually a full-page figure (only the caption and header are text) or a scan; whatever is inside an image is not searchable."); }
      else { label = `Poor extraction · ${Math.round(100 * qd.recognisable)}% words recognised`; }
    } else if (qd.level === "sparse") {
      cls = "sparse"; label = `Sparse page · ${fmt(qd.page_chars)} chars`;
      lines.push("Little text came out of this page, often because most of it is a figure or table rendered as an image. Content inside images is not searchable.");
    } else if (defects) {
      cls = "defects"; label = `Text defects · ${defects}`;
    }
    if (qd.recognisable != null && qd.recognisable < 0.8)
      lines.push(`Only ${Math.round(100 * qd.recognisable)}% of this article's extracted words are recognisable vocabulary.`);
    if (defects) {
      const parts = [];
      if (qd.hyphen_breaks) parts.push(`${qd.hyphen_breaks} line-end hyphen break${qd.hyphen_breaks > 1 ? "s" : ""} (“differ- ences”)`);
      if (qd.ligatures) parts.push(`${qd.ligatures} ligature glyph${qd.ligatures > 1 ? "s" : ""} (“ﬁ” as one character)`);
      lines.push(`This passage contains ${parts.join(" and ")}. An exact-phrase search will miss those words.`);
    }
    return { label, cls, note: lines.join(" ") };
  }

  function card(h, selected) {
    const c = el("article", "hit" + (selected ? " selected" : ""));
    c.appendChild(el("h3", null, h.title));
    const where = el("div", "where");
    const a = el("a", null, h.pmcid);
    a.href = "https://pmc.ncbi.nlm.nih.gov/articles/" + encodeURIComponent(h.pmcid) + "/";
    a.target = "_blank"; a.rel = "noopener noreferrer";
    a.title = "Open the article on PubMed Central";
    where.append(a, el("span", null, "page " + h.page));
    if (h.score != null) where.append(el("span", null, "BM25 " + h.score.toFixed(2)));
    const b = badgeFor(h.quality || {});
    const btn = el("button", "badge " + b.cls, b.label);
    btn.type = "button"; btn.title = b.note; btn.setAttribute("aria-expanded", "false");
    where.appendChild(btn);
    c.appendChild(where);
    const p = el("div", "passage"); p.innerHTML = h.passage_html;
    c.appendChild(p);
    const note = el("p", "qnote", b.note); note.hidden = true;
    c.appendChild(note);
    btn.addEventListener("click", () => {
      note.hidden = !note.hidden;
      btn.setAttribute("aria-expanded", String(!note.hidden));
    });
    return c;
  }

  // ------------------------------------------------------------ corpus panel
  async function loadCorpus() {
    try {
      const c = await (await fetch("/api/corpus")).json();
      if (!c.articles) return;
      state.median = c.median_page_chars || state.median;
      const stats = $("stats");
      for (const [k, v] of [["Articles", fmt(c.articles)], ["Pages", fmt(c.pages)], ["Passages", fmt(c.passages)], ["Index", c.index_mb + " MB"]]) {
        const w = el("div"); w.append(el("dt", null, k), el("dd", null, v)); stats.appendChild(w);
      }
      const f = $("finding");
      f.append(el("span", "big", c.damage_rate + "%"),
        `of ${fmt(c.quotes)} quotes taken from the publishers' XML did not survive PDF extraction intact (${fmt(c.quotes_damaged)}). ` +
        `BM25 still found ${fmt(Math.round(c.recall_at_10 * c.quotes))} of ${fmt(c.quotes)} in the top 10. ` +
        `${fmt(c.articles_unsearchable)} articles have no usable text. `);
      const a = el("a", null, "Method and caveats");
      a.href = "/README.md"; a.target = "_blank"; a.rel = "noopener";
      f.appendChild(a);
    } catch (_) { /* panel is optional */ }
  }

  // ------------------------------------------------------------------ events
  input.addEventListener("input", scheduleSuggest);
  input.addEventListener("keydown", (e) => {
    const open = !dd.hidden;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) { if (state.lastSuggest && state.lastSuggest.q === input.value.trim()) renderDropdown(state.lastSuggest); else scheduleSuggest(); return; }
      setActive(state.active + 1);
    } else if (e.key === "ArrowUp") {
      if (!open) return;
      e.preventDefault(); setActive(state.active - 1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && state.active >= 0) choose(state.options[state.active]);
      else runSearch(input.value.trim());
    } else if (e.key === "Escape") {
      if (open) { e.preventDefault(); closeDropdown(); }
    } else if (e.key === "Tab") closeDropdown();
  });
  input.addEventListener("blur", () => setTimeout(closeDropdown, 120));
  dd.addEventListener("mousedown", (e) => {
    const n = e.target.closest('[role="option"]');
    if (!n) return;
    e.preventDefault();                     // keep focus in the input
    choose(state.options[Number(n.dataset.i)]);
  });
  dd.addEventListener("mousemove", (e) => {
    const n = e.target.closest('[role="option"]');
    if (n && Number(n.dataset.i) !== state.active) setActive(Number(n.dataset.i));
  });
  $("filter-clear").addEventListener("click", () => {
    setFilter(null, ""); input.placeholder = "Search 86,308 passages, or start typing a title";
    runSearch(input.value.trim()); input.focus();
  });
  fuzzyBox.addEventListener("change", () => { if (input.value.trim() || state.key) runSearch(input.value.trim()); });
  for (const b of document.querySelectorAll(".examples button"))
    b.addEventListener("click", () => { input.value = b.dataset.q; runSearch(b.dataset.q); });

  // ------------------------------------------------------------------- start
  const init = new URLSearchParams(location.search);
  if (init.get("fuzzy") === "0") fuzzyBox.checked = false;
  const key = init.get("key");
  if (key && /^PMC\d+\.\d+$/.test(key)) setFilter(key, "");
  loadCorpus();
  if (init.get("q") || state.key) { input.value = init.get("q") || ""; runSearch(input.value.trim()); }
  // ?suggest=<text> opens the dropdown for that text (linking, screenshots)
  const sg = init.get("suggest");
  if (sg) { input.value = sg; input.focus(); fetchSuggest(sg.trim()); }
})();
