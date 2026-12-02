"""Passage search: CLI and a local web page with search-as-you-type.

  python search/search.py "your query"            # CLI, exact BM25 (unchanged behaviour)
  python search/search.py --fuzzy "your query"    # CLI with typo tolerance
  python search/search.py --serve [--port 8765]   # http://127.0.0.1:8765

Indexes used (both read-only here):
  pmc_passages  the main BM25 index (built by scripts/03_index.py, never modified)
  pmc_titles    a separate 1,924-doc completion index for title autocomplete
                (built by search/build_titles_index.py)

Prefix matching:
  titles    completion suggester (in-memory FST, fuzzy prefix support)
  passages  match_bool_prefix on the existing `text` field (no extra index):
            every term but the last is matched as a term, the last as a prefix
            (max 50 expansions). With typo tolerance on, it is OR-ed with a
            fuzzy `match` so a misspelt final word ("nuro") can still match.
Ranking (stage 3): fuzziness is a per-term fallback (FUZZY_FALLBACK_MIN_HITS)
  and BM25 is multiplied by an extraction-quality weight (pmc_passages_q).
Typo tolerance: "fuzziness": "AUTO" (0 edits up to 2 chars, 1 for 3-5, 2 for
  6+), prefix_length 1 (the first letter must be right, which keeps expansion
  counts and wrong matches down). "Did you mean" uses the phrase suggester
  over the corpus's own vocabulary with suggest_mode "missing": only words
  that occur nowhere in the corpus are corrected. With "always" it proposed a
  change for 104 of 300 correctly spelt queries (minimum -> maximum); with
  "missing", 0 of 300, while still fixing 227 of 300 single-typo words. The
  dropdown additionally offers a correction only when the typed text matches
  nothing as a prefix, so half-typed words ("cirr") are never "corrected".

Safety: passage text reaches the browser only through OpenSearch's
highlighter with encoder "html", so corpus text is HTML-escaped and only the
<mark> tags added by the highlighter are markup. Titles and other fields are
sent as JSON strings and escaped in the browser.
"""
import argparse, csv, html, json, os, re, statistics, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from opensearchpy import OpenSearch

INDEX = os.environ.get("PPS_INDEX", "pmc_passages")
TITLES = os.environ.get("PPS_TITLES", "pmc_titles")
os_ = OpenSearch("http://localhost:9200", timeout=30)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HL = {"encoder": "html", "pre_tags": ["<mark>"], "post_tags": ["</mark>"]}
FUZZ = {"fuzziness": "AUTO", "prefix_length": 1}

# Fuzziness is a fallback, decided per query term: a term is expanded with
# fuzziness only if it occurs exactly in fewer than this many passages.
# Chosen on 300 corpus words with one synthetic typo each and their 300 correct
# originals: at 3, 287/300 typos fall back and 8/300 correct words are fuzzed
# (each of those occurs in <= 2 of 86,308 passages, so exact search would show
# at most 2 results anyway). At 1 (only zero-hit terms) 277/300 typos fall back:
# the 10 lost are typos that collide with extraction debris ("caried", "emai").
# At 10, 27/300 correct words would be fuzzed for 5 more typos caught.
FUZZY_FALLBACK_MIN_HITS = 3

# Extraction-quality weighting: BM25 x quality_weight, a field in [0.90, 1.00]
# stored on the pmc_passages_q copy (search/build_quality_index.py). If that
# index is absent the page falls back to plain BM25 on pmc_passages.
QUALITY_INDEX = os.environ.get("PPS_QUALITY_INDEX", "pmc_passages_q")
QUALITY_WEIGHTING = True
RANK_INDEX = INDEX   # set by load_quality() to QUALITY_INDEX when available

# ---------------------------------------------------------------- exact search
def search(q, k=10):
    """The original search, unchanged: exact BM25 match, full passage highlighted."""
    body = {"size": k, "_source": ["key", "pmcid", "title", "page", "chunk"],
            "query": {"match": {"text": q}},
            "highlight": {"encoder": "html", "pre_tags": ["<mark>"], "post_tags": ["</mark>"],
                          "fields": {"text": {"number_of_fragments": 0}}}}
    r = os_.search(index=INDEX, body=body)
    out = []
    for h in r["hits"]["hits"]:
        s = h["_source"]
        out.append({"id": h["_id"], "score": round(h["_score"], 2), "title": s["title"], "pmcid": s["pmcid"],
                    "page": s["page"], "passage_html": h.get("highlight", {}).get("text", [""])[0]})
    return {"total": r["hits"]["total"]["value"], "total_is_lower_bound": r["hits"]["total"]["relation"] == "gte", "took_ms": r["took"], "hits": out}


# ------------------------------------------------------- extraction quality data
# Loaded once from the pipeline's own outputs (read-only). If the build files
# are missing the page still works, just without badges.
PAGE_CHARS, ARTICLE, CORPUS = {}, {}, {}
def load_quality():
    global RANK_INDEX
    try:
        if QUALITY_WEIGHTING and os_.indices.exists(index=QUALITY_INDEX):
            RANK_INDEX = QUALITY_INDEX
    except Exception:
        pass
    try:
        with open(os.path.join(ROOT, "data", "build", "pages.jsonl")) as fh:
            for line in fh:
                p = json.loads(line); PAGE_CHARS[(p["key"], p["page"])] = p["chars"]
    except OSError:
        pass
    try:
        for r in csv.DictReader(open(os.path.join(ROOT, "results", "articles.csv"))):
            ARTICLE[r["key"]] = {"recognisable": float(r["recognisable_word_share"]),
                                 "no_text_layer": r["no_text_layer"] == "True"}
    except OSError:
        pass
    try:
        m = json.load(open(os.path.join(ROOT, "results", "metrics.json")))
        c, b = m["corpus"], m["eval_b_publisher_xml_phrase"]
        CORPUS.update({
            "articles": c["pdfs"], "pages": c["pages"], "passages": c["passages_indexed"],
            "index_mb": round(c["index_size_bytes"] / 1e6), "median_page_chars": m["chars_per_page"]["percentiles"]["p50"],
            "quotes_damaged": round(b["queries"] * (1 - b["phrase_intact_in_one_passage"])),
            "quotes": b["queries"], "damage_rate": round(100 * (1 - b["phrase_intact_in_one_passage"]), 1),
            "recall_at_10": b["recall_at_10"], "articles_unsearchable": c["articles_effectively_unsearchable"],
            "pages_lt_200": c["pages_lt_200_chars"]})
    except (OSError, KeyError):
        pass

LIG = re.compile("[ﬀ-ﬆ]")
HYPH = re.compile(r"\w[-­‐‑]\s+\w")
def quality(key, page, text):
    """Per-result extraction signals. Thresholds match the README's tail buckets."""
    chars = PAGE_CHARS.get((key, page))
    art = ARTICLE.get(key, {})
    level = "ok"
    if chars is not None and chars < 200: level = "poor"
    elif chars is not None and chars < 500: level = "sparse"
    if art.get("recognisable", 1) < 0.8: level = "poor"
    return {"page_chars": chars, "level": level,
            "recognisable": art.get("recognisable"),
            "ligatures": len(LIG.findall(text)), "hyphen_breaks": len(HYPH.findall(text))}


# ------------------------------------------------------------- web query paths
def passage_query(q, fuzzy, prefix):
    if prefix:
        base = {"match_bool_prefix": {"text": {"query": q, **(FUZZ if fuzzy else {})}}}
    else:
        base = {"match": {"text": {"query": q, **(FUZZ if fuzzy else {})}}}
    if fuzzy and prefix:
        # match_bool_prefix never fuzzes its final (prefix) term, so a typo in
        # the word being typed would find nothing; add a fuzzy match as well.
        return {"bool": {"should": [base, {"match": {"text": {"query": q, **FUZZ}}}]}}
    return base

def term_stats(q):
    """Analyzed query terms in order (repeats kept) and each term's exact
    document frequency in the passage index. One termvectors call on an
    artificial document, so the tokenisation is the index's own analyzer."""
    tv = os_.termvectors(index=INDEX, body={"doc": {"text": q}, "term_statistics": True,
                                            "field_statistics": False, "fields": ["text"]})
    terms = tv.get("term_vectors", {}).get("text", {}).get("terms", {})
    toks = sorted((tok["position"], t) for t, v in terms.items() for tok in v.get("tokens", []))
    return [t for _, t in toks], {t: v.get("doc_freq", 0) for t, v in terms.items()}

def fallback_query(q, fuzzy):
    """Full-search query with fuzziness as a per-term fallback.
    Returns (query, expanded_terms). With nothing to expand, the query is the
    plain exact `match`, so scores are identical to the published baseline.
    Otherwise each term is a `term` clause (exact, same BM25 as `match`) unless
    it occurs in fewer than FUZZY_FALLBACK_MIN_HITS passages, in which case it
    becomes a fuzzy `match` for that term alone."""
    exact = {"match": {"text": q}}
    if not fuzzy:
        return exact, []
    toks, df = term_stats(q)
    expanded = sorted({t for t in toks if df.get(t, 0) < FUZZY_FALLBACK_MIN_HITS})
    if not expanded:
        return exact, []
    return {"bool": {"should": [{"match": {"text": {"query": t, **FUZZ}}} if t in expanded
                                else {"term": {"text": t}} for t in toks]}}, expanded

def prefix_fallback_query(q, fuzzy):
    """Dropdown query: exact match_bool_prefix (earlier words exact, last word as
    a prefix), plus a fuzzy clause only for terms that fall back: complete
    words with fewer than FUZZY_FALLBACK_MIN_HITS exact hits, and the word
    being typed if fewer than that many passages contain a word starting with it."""
    exact = {"match_bool_prefix": {"text": q}}
    if not fuzzy:
        return exact, []
    toks, df = term_stats(q)
    if not toks:
        return exact, []
    typing = not q.endswith(" ")
    done, last = (toks[:-1], toks[-1]) if typing else (toks, None)
    expanded = {t for t in done if df.get(t, 0) < FUZZY_FALLBACK_MIN_HITS}
    if last is not None:
        n = os_.count(index=INDEX, body={"query": {"prefix": {"text": last}}})["count"]
        if n < FUZZY_FALLBACK_MIN_HITS:
            expanded.add(last)
    if not expanded:
        return exact, []
    return {"bool": {"should": [exact] + [{"match": {"text": {"query": t, **FUZZ}}} for t in sorted(expanded)]}}, sorted(expanded)

def quality_weighted(query):
    """BM25 x quality_weight (0.90-1.00). Needs the pmc_passages_q index."""
    return {"function_score": {"query": query,
                               "field_value_factor": {"field": "quality_weight", "factor": 1.0,
                                                      "modifier": "none", "missing": 1.0},
                               "boost_mode": "multiply"}}

def ranked(query):
    return quality_weighted(query) if RANK_INDEX == QUALITY_INDEX else query

def with_filter(query, key):
    return {"bool": {"must": [query], "filter": [{"term": {"key": key}}]}} if key else query

def dym_body(q):
    return {"size": 0, "suggest": {"text": q, "dym": {"phrase": {
        "field": "text", "size": 1, "max_errors": 2, "confidence": 1.0,
        "direct_generator": [{"field": "text", "suggest_mode": "missing", "min_word_length": 3, "prefix_length": 1}],
        "highlight": {"pre_tag": "<em>", "post_tag": "</em>"}}}}}

def parse_dym(resp, q):
    try:
        opt = resp["suggest"]["dym"][0]["options"]
    except (KeyError, IndexError):
        return None
    if not opt or opt[0]["text"].strip().lower() == q.strip().lower():
        return None
    # highlighted is built by OpenSearch from corpus terms; escape everything
    # and re-allow only the <em> it adds.
    hl = html.escape(opt[0].get("highlighted", opt[0]["text"]))
    hl = hl.replace("&lt;em&gt;", "<em>").replace("&lt;/em&gt;", "</em>")
    return {"text": opt[0]["text"], "html": hl}

def title_suggest_body(prefix, fuzzy, size=6):
    s = {"exact": {"prefix": prefix, "completion": {"field": "suggest", "size": size, "skip_duplicates": True}}}
    if fuzzy:
        s["fuzzy"] = {"prefix": prefix, "completion": {"field": "suggest", "size": size, "skip_duplicates": True,
                                                       "fuzzy": {"fuzziness": "AUTO", "prefix_length": 1}}}
    return {"_source": ["key", "pmcid", "title"], "suggest": s}

def suggest(q, key=None, fuzzy=True):
    """Dropdown: up to 5 titles + top 3 passages + did-you-mean, one msearch."""
    t0 = time.perf_counter()
    q = q.strip()[:200]
    out = {"q": q, "titles": [], "passages": [], "did_you_mean": None, "took_ms": 0}
    if len(q) < 2:
        return out
    pq, expanded = prefix_fallback_query(q, fuzzy)
    pbody = {"size": 3, "_source": ["key", "pmcid", "title", "page", "text"],
             "query": ranked(with_filter(pq, key)),
             "highlight": {**HL, "fields": {"text": {"fragment_size": 160, "number_of_fragments": 1,
                                                     "no_match_size": 160}}}}
    searches = [{"index": TITLES}, title_suggest_body(q, bool(expanded)), {"index": RANK_INDEX}, pbody]
    if fuzzy:
        # Did-you-mean, plus a cheap check: does the text already match as an
        # exact prefix (all terms)? Half-typed words ("cirr") are not typos, so the dropdown
        # only offers a correction when nothing matches as typed ("nuro").
        searches += [{"index": INDEX}, dym_body(q),
                     {"index": INDEX}, {"size": 0, "terminate_after": 1, "track_total_hits": 1,
                                        "query": with_filter({"match_bool_prefix": {"text": {"query": q, "operator": "and"}}}, key)}]
    r = os_.msearch(body=searches)
    out["took_ms"] = r.get("took", 0)
    tr, pr = r["responses"][0], r["responses"][1]
    exact = tr.get("suggest", {}).get("exact", [{}])[0].get("options", [])
    fuzz = tr.get("suggest", {}).get("fuzzy", [{}])[0].get("options", []) if expanded else []
    dym = None
    if fuzzy and r["responses"][3].get("hits", {}).get("total", {}).get("value", 0) == 0:
        dym = parse_dym(r["responses"][2], q)
    corrected = []
    if dym and len(exact) < 5:
        # The fuzzy completion ranks by shared prefix length, so "nuro" prefers
        # "Nursing" over "Neuro...". Ask again with the corpus-based correction.
        r2 = os_.search(index=TITLES, body=title_suggest_body(dym["text"], False))
        out["took_ms"] += r2.get("took", 0)
        corrected = r2.get("suggest", {}).get("exact", [{}])[0].get("options", [])
    seen = set()
    for via, opts in (("prefix", exact), ("corrected", corrected), ("fuzzy", fuzz)):
        for o in opts:
            s = o["_source"]
            if s["key"] in seen: continue
            seen.add(s["key"])
            out["titles"].append({"key": s["key"], "pmcid": s["pmcid"], "title": s["title"], "via": via})
    out["titles"] = out["titles"][:5]
    for h in pr.get("hits", {}).get("hits", []):
        s = h["_source"]
        out["passages"].append({"id": h["_id"], "key": s["key"], "pmcid": s["pmcid"], "title": s["title"],
                                "page": s["page"], "score": round(h["_score"], 2),
                                "passage_html": h.get("highlight", {}).get("text", [""])[0],
                                "quality": quality(s["key"], s["page"], s["text"])})
    out["did_you_mean"] = dym
    out["expanded"] = expanded
    out["fuzzy_min_hits"] = FUZZY_FALLBACK_MIN_HITS
    out["server_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out

def full_search(q, key=None, fuzzy=True, size=10):
    t0 = time.perf_counter()
    q = q.strip()[:500]
    if not q and not key:
        return {"q": q, "hits": [], "total": 0, "took_ms": 0, "did_you_mean": None}
    expanded = []
    if q:
        query, sort = fallback_query(q, fuzzy), None
        query, expanded = query
    else:  # an article picked with no query: its passages in reading order
        query, sort = {"match_all": {}}, [{"page": "asc"}, {"chunk": "asc"}]
    body = {"size": size, "_source": ["key", "pmcid", "title", "page", "chunk", "text"],
            "query": ranked(with_filter(query, key)) if q else with_filter(query, key),
            "highlight": {**HL, "fields": {"text": {"number_of_fragments": 0}}}}
    if sort: body["sort"] = sort
    searches = [{"index": RANK_INDEX}, body]
    if q:
        searches += [{"index": INDEX}, dym_body(q)]
    r = os_.msearch(body=searches)
    res = r["responses"][0]
    hits = []
    for h in res["hits"]["hits"]:
        s = h["_source"]
        # No highlight (match_all browse): escape the raw text here instead.
        ph = h.get("highlight", {}).get("text", [None])[0] or html.escape(s["text"])
        hits.append({"id": h["_id"], "key": s["key"], "pmcid": s["pmcid"], "title": s["title"],
                     "page": s["page"], "score": round(h["_score"], 2) if h.get("_score") else None,
                     "passage_html": ph, "quality": quality(s["key"], s["page"], s["text"])})
    return {"q": q, "key": key, "fuzzy": fuzzy, "expanded": expanded, "fuzzy_min_hits": FUZZY_FALLBACK_MIN_HITS,
            "quality_weighted": RANK_INDEX == QUALITY_INDEX,
            "hits": hits, "total": res["hits"]["total"]["value"],
            "total_is_lower_bound": res["hits"]["total"]["relation"] == "gte",
            "took_ms": res["took"], "did_you_mean": parse_dym(r["responses"][1], q) if q else None,
            "server_ms": round((time.perf_counter() - t0) * 1000, 1)}


# ------------------------------------------------------------------------ CLI
def cli(q, fuzzy=False):
    if not fuzzy:
        res = search(q)
    else:
        res = full_search(q, fuzzy=True)
        if res["did_you_mean"]: print(f"did you mean: {res['did_you_mean']['text']}")
    print(f"{res['total']}{'+' if res['total_is_lower_bound'] else ''} matching passages, {res['took_ms']} ms\n")
    for i, h in enumerate(res["hits"], 1):
        txt = html.unescape(re.sub(r"<mark>(.*?)</mark>", "\033[1;33m\\1\033[0m", h["passage_html"]))
        print(f"[{i}] {h['title']}\n    {h['pmcid']}  page {h['page']}  score {h['score']}\n    {txt}\n")


# --------------------------------------------------------------------- server
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/app.css": ("app.css", "text/css; charset=utf-8")}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, ctype, data):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u = urlparse(self.path); qs = parse_qs(u.query)
        arg = lambda k, d="": qs.get(k, [d])[0]
        key = arg("key") or None
        if key and not re.fullmatch(r"PMC\d+\.\d+", key): key = None
        fuzzy = arg("fuzzy", "1") != "0"
        try:
            if u.path == "/api/suggest":
                return self.send(200, "application/json", json.dumps(suggest(arg("q"), key, fuzzy)).encode())
            if u.path == "/api/search":
                return self.send(200, "application/json", json.dumps(full_search(arg("q"), key, fuzzy)).encode())
            if u.path == "/api/corpus":
                return self.send(200, "application/json", json.dumps(CORPUS).encode())
        except Exception as e:  # report, don't crash the server
            return self.send(502, "application/json", json.dumps({"error": type(e).__name__}).encode())
        if u.path in STATIC:
            f, ctype = STATIC[u.path]
            return self.send(200, ctype, open(os.path.join(HERE, f), "rb").read())
        if u.path == "/README.md":
            return self.send(200, "text/plain; charset=utf-8", open(os.path.join(ROOT, "README.md"), "rb").read())
        self.send(404, "text/plain", b"not found")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="*"); ap.add_argument("--serve", action="store_true")
    ap.add_argument("--fuzzy", action="store_true"); ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    if a.serve:
        load_quality()
        print(f"http://127.0.0.1:{a.port}"); ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
    elif a.query:
        cli(" ".join(a.query), fuzzy=a.fuzzy)
    else:
        ap.print_help()
