"""Metrics, mechanical failure classification, chars-per-page distribution, charts.

Everything here is deterministic and rule-based: no model, no human labels.
Writes small, committable files to results/.

Tokenisation used for matching: lowercase, then regex \\w+ (Unicode word
characters). This approximates OpenSearch's standard analyzer: it splits on
hyphens and punctuation and, like the index, does NOT fold ligatures
(U+FB01 'ﬁ' stays a distinct character).

EVAL B hit rule: a returned passage counts as the right one if it is from the
same article AND contains >= 80% of the phrase's tokens. Exact rule: the
phrase's token sequence appears contiguously in one passage.

FAILURE CLASSIFIER (first matching rule wins), applied to each Eval B phrase:
  1 no_text_layer     article averages < 200 non-whitespace chars per page
  2 retrieval         phrase tokens contiguous inside one passage of the article
                      (sub: duplicate = exact phrase also in >= 1 other passage)
  3 chunk_boundary    contiguous in the article's token stream, but only across
                      a passage boundary (sub: page break vs. within page)
  4 garbled:ligature  contiguous only after Unicode NFKC normalisation
  5 garbled:hyphen    contiguous only after NFKC + joining "word- word" splits
  6 garbled:spacing   letters/digits match only after deleting all spaces and
                      punctuation and folding diacritics (words run together,
                      split apart, or accents detached: "a ˜nadidos")
  7 garbled:encoding  article's extracted words are < 50% recognisable
                      (recognisable = appears anywhere in the corpus's XML text);
                      encoding_partial: some passage of >= 30 words is < 30%
                      recognisable (a page or font with a broken encoding)
  7b garbled:glyph   phrase aligns except <= 2 tokens whose glyphs were
                      substituted or dropped (PGC1α->PGC1, β->b, These->Tese)
  8 table_figure      phrase came from a table row or figure/table caption
  9 inserted_text     tokens appear in order within a span <= 3x phrase length
                      (running headers, footers, line numbers, superscripts
                      injected mid-sentence)
 10 column_order      >= 70% of tokens present but not in order nearby (reading order:
                      two-column interleaving, sidebars or tables dropped mid-sentence)
 11 not_in_pdf_text   < 70% of tokens present: the XML text is not in the
                      PDF's text layer in any recognisable form (equations or
                      symbols rendered as glyph art, text in images, or
                      XML/PDF content mismatch)
"""
import bisect, csv, difflib, json, math, os, re, sys, unicodedata
from collections import Counter, defaultdict
from opensearchpy import OpenSearch

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
OUT = sys.argv[2] if len(sys.argv) > 2 else "results"
INDEX = os.environ.get("PPS_INDEX", "pmc_passages")
B = os.path.join(DATA, "build")
os.makedirs(OUT, exist_ok=True)
os_ = OpenSearch("http://localhost:9200", timeout=60)

TOK = re.compile(r"\w+")
HYPH = re.compile(r"(\w)[-­‐‑]\s+(\w)")
def raw_toks(s): return TOK.findall(s.lower())
def nfkc(s): return unicodedata.normalize("NFKC", s)
def dehyph(s): return HYPH.sub(r"\1\2", s)
def fold(s):  # NFKD, drop combining marks and spacing modifiers (a ˜nadidos -> a nadidos)
    return "".join(c for c in unicodedata.normalize("NFKD", s) if unicodedata.category(c) not in ("Mn", "Sk"))
def alnum(s): return "".join(TOK.findall(fold(nfkc(s)).lower())).replace("_", "")
def contains(hay, needle):
    return (" " + " ".join(needle) + " ") in (" " + " ".join(hay) + " ")
def wilson(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))
def pct(xs, q):
    xs = sorted(xs); i = (len(xs) - 1) * q; lo = int(i)
    return xs[lo] if lo == len(xs) - 1 else xs[lo] + (xs[lo + 1] - xs[lo]) * (i - lo)

# ---------------- load ----------------
manifest = {}
for l in open(os.path.join(DATA, "manifest.jsonl")):
    m = json.loads(l)
    if m.get("status") == "ok": manifest[m["key"]] = m
pages = [json.loads(l) for l in open(os.path.join(B, "pages.jsonl"))]
passages = {}
doc_passages = defaultdict(list)
for l in open(os.path.join(B, "passages.jsonl")):
    p = json.loads(l); passages[p["id"]] = p; doc_passages[p["key"]].append(p)
for k in doc_passages: doc_passages[k].sort(key=lambda p: (p["page"], p["chunk"]))
gt = {d["key"]: d["units"] for d in map(json.loads, open(os.path.join(B, "gt_units.jsonl")))}
eval_a = [json.loads(l) for l in open(os.path.join(B, "eval_a.jsonl"))]
eval_b = [json.loads(l) for l in open(os.path.join(B, "eval_b.jsonl"))]
info = json.load(open(os.path.join(B, "eval_info.json")))
idx_stats = json.load(open(os.path.join(B, "index_stats.json")))

# ---------------- per-article quality ----------------
vocab = set()
for units in gt.values():
    for u in units:
        vocab.update(t for t in raw_toks(nfkc(u["text"])) if t.isalpha() and len(t) >= 3)
doc_pages = defaultdict(list)
for p in pages: doc_pages[p["key"]].append(p)
doc_q = {}
for k in manifest:
    pg = doc_pages.get(k, [])
    chars = sum(p["chars"] for p in pg)
    words = [t for p in doc_passages.get(k, []) for t in raw_toks(p["text"]) if t.isalpha() and len(t) >= 3]
    rec = sum(1 for t in words if t in vocab) / len(words) if words else 0.0
    worst = 1.0
    for p in doc_passages.get(k, []):
        w = [t for t in raw_toks(p["text"]) if t.isalpha() and len(t) >= 3]
        if len(w) >= 30: worst = min(worst, sum(1 for t in w if t in vocab) / len(w))
    doc_q[k] = {"pages": len(pg), "chars_per_page": chars / len(pg) if pg else 0, "recognisable": rec,
                "worst_passage_recognisable": worst}
def no_text(k): return doc_q[k]["chars_per_page"] < 200
def garbled_doc(k): return not no_text(k) and doc_q[k]["recognisable"] < 0.5

# ---------------- Eval A ----------------
def rr(rank): return 1.0 / rank if rank else 0.0
nA = len(eval_a)
A = {"queries": nA, "recall_at_1": sum(r["rank"] == 1 for r in eval_a) / nA,
     "recall_at_10": sum(1 for r in eval_a if r["rank"] and r["rank"] <= 10) / nA,
     "mrr_at_100": sum(rr(r["rank"]) for r in eval_a) / nA,
     "passages_skipped_no_qualifying_window": info["a_passages_skipped_no_window"]}

def phrase_count(phrase):
    r = os_.count(index=INDEX, body={"query": {"match_phrase": {"text": phrase}}})
    return r["count"]

a_rows, a_fail = [], Counter()
for r in eval_a:
    cat = ""
    if r["rank"] != 1:
        n = phrase_count(r["phrase"])
        top_has = r["top"] and contains(raw_toks(passages[r["top"][0]]["text"]), raw_toks(r["phrase"]))
        if n > 1 and top_has:
            cat = "duplicate_text"
        else:
            same = r["top"] and passages[r["top"][0]]["key"] == passages[r["pid"]]["key"]
            cat = "genuine_retrieval:" + ("outranked_by_same_article" if same else "outranked_by_other_article")
        a_fail[("miss@10:" if not r["rank"] or r["rank"] > 10 else "rank2-10:") + cat] += 1
    a_rows.append({"passage_id": r["pid"], "phrase": r["phrase"], "rank": r["rank"] or "", "category": cat})
A["non_rank1_breakdown"] = dict(sorted(a_fail.items()))

# Diagnostic: the same phrases as an exact phrase query. Separates "is the
# text indexed intact?" (phrase query) from "does BM25 rank it first?" (match).
def phrase_rank(phrase, pid):
    r = os_.search(index=INDEX, body={"size": 100, "_source": False,
                                      "query": {"match_phrase": {"text": phrase}}})
    ids = [h["_id"] for h in r["hits"]["hits"]]
    return ids.index(pid) + 1 if pid in ids else None
pr = [phrase_rank(r["phrase"], r["pid"]) for r in eval_a]
A["diagnostic_match_phrase"] = {
    "found_anywhere_in_top_100": sum(1 for x in pr if x) / nA,
    "recall_at_1": sum(1 for x in pr if x == 1) / nA,
    "recall_at_10": sum(1 for x in pr if x and x <= 10) / nA}

# ---------------- Eval B ----------------
def glyph_match(P, stream, pos):
    """Phrase aligns with the PDF text except for <= 2 substituted tokens that
    are near-identical (char ratio >= 0.6: PGC1α->PGC1, These->Tese) or both
    <= 2 chars (β->b), or a dropped 1-2 char symbol token. No insertions."""
    L = len(P); cands = set()
    for j, t in enumerate(P[:3]):
        for i in pos.get(t, []): cands.add(max(0, i - j))
    for st in cands:
        win = stream[st:st + L + 2]
        ops = [o for o in difflib.SequenceMatcher(a=P, b=win, autojunk=False).get_opcodes() if o[0] != "equal"]
        if ops and ops[-1][0] == "insert" and ops[-1][1] == L: ops = ops[:-1]
        if ops and ops[0][0] == "insert" and ops[0][2] == 0: ops = ops[1:]
        if not ops or len(ops) > 2: continue
        ok = True
        for tag, i1, i2, j1, j2 in ops:
            a, b = "".join(P[i1:i2]), "".join(win[j1:j2])
            if tag == "replace" and i2 - i1 <= 2 and j2 - j1 <= 2 and \
                    (difflib.SequenceMatcher(a=a, b=b).ratio() >= 0.6 or (len(a) <= 2 and len(b) <= 2)):
                continue
            if tag == "delete" and i2 - i1 == 1 and len(a) <= 2:
                continue
            ok = False; break
        if ok: return True
    return False

def classify(r):
    k = r["key"]; P = raw_toks(r["phrase"])
    ps = doc_passages.get(k, [])
    if not ps or no_text(k): return "no_text_layer", ""
    toks_by_p = [raw_toks(p["text"]) for p in ps]
    if any(contains(t, P) for t in toks_by_p):
        dup = phrase_count(r["phrase"]) > 1
        return "retrieval", "duplicate" if dup else "genuine"
    stream, owner = [], []
    for i, t in enumerate(toks_by_p): stream += t; owner += [i] * len(t)
    if contains(stream, P):
        s = (" " + " ".join(stream) + " ").index(" " + " ".join(P) + " ")
        ti = (" " + " ".join(stream))[:s + 1].count(" ")  # token index of match start
        a, b = ps[owner[ti]], ps[owner[min(ti + len(P) - 1, len(owner) - 1)]]
        return "chunk_boundary", "page_break" if a["page"] != b["page"] else "within_page"
    full = "\n".join(p["text"] for p in ps)
    Pn = raw_toks(nfkc(r["phrase"]))
    if contains(raw_toks(nfkc(full)), Pn): return "garbled", "ligature_or_unicode"
    norm_stream = raw_toks(dehyph(nfkc(full)).lower())
    if contains(norm_stream, raw_toks(dehyph(nfkc(r["phrase"])))): return "garbled", "line_end_hyphenation"
    if len(alnum(r["phrase"])) >= 20 and alnum(r["phrase"]) in alnum(full): return "garbled", "spacing"
    if garbled_doc(k): return "garbled", "encoding"
    if doc_q[k]["worst_passage_recognisable"] < 0.3: return "garbled", "encoding_partial"
    pos = defaultdict(list)
    for i, t in enumerate(norm_stream): pos[t].append(i)
    Pn2 = raw_toks(dehyph(nfkc(r["phrase"])))
    if glyph_match(Pn2, norm_stream, pos): return "garbled", "glyph_substituted_or_dropped"
    if r["unit_type"] in ("table_row", "caption"): return "table_figure", r["unit_type"]
    # in-order with small gaps?
    present = sum(1 for t in Pn2 if t in pos) / max(1, len(Pn2))
    for st in pos.get(Pn2[0], []) if Pn2 else []:
        cur, ok = st, True
        for t in Pn2[1:]:
            lst = pos.get(t, []); j = bisect.bisect_right(lst, cur)
            if j == len(lst) or lst[j] - st > 3 * len(Pn2): ok = False; break
            cur = lst[j]
        if ok: return "inserted_text", ""
    if present >= 0.7: return "column_order", ""
    return "not_in_pdf_text", ""

nB = len(eval_b); b_rows = []
miss_cat, defect_cat = Counter(), Counter()
found_ranks, exact_in_passage_n = [], 0
for r in eval_b:
    P = raw_toks(r["phrase"]); Pset = Counter(P)
    frank = None
    for i, pid in enumerate(r["top"], 1):
        p = passages[pid]
        if p["key"] != r["key"]: continue
        pt = Counter(raw_toks(p["text"]))
        if sum(min(c, pt[t]) for t, c in Pset.items()) / max(1, len(P)) >= 0.8:
            frank = i; break
    found_ranks.append(frank)
    cat, sub = classify(r)
    exact = cat == "retrieval"
    exact_in_passage_n += exact
    found10 = frank is not None and frank <= 10
    label = cat + (":" + sub if sub else "")
    if not exact: defect_cat[label] += 1
    if not found10: miss_cat[label] += 1
    b_rows.append({"key": r["key"], "unit_type": r["unit_type"], "phrase": r["phrase"],
                   "rank": frank or "", "found_at_10": found10, "phrase_intact_in_one_passage": exact,
                   "category": "ok" if (exact and found10) else label})

B_ = {"queries": nB, "recall_at_1": sum(1 for x in found_ranks if x == 1) / nB,
      "recall_at_10": sum(1 for x in found_ranks if x and x <= 10) / nB,
      "mrr_at_100": sum(rr(x) for x in found_ranks) / nB,
      "phrase_intact_in_one_passage": exact_in_passage_n / nB,
      "misses_at_10": nB - sum(1 for x in found_ranks if x and x <= 10),
      "miss_breakdown": dict(miss_cat.most_common()),
      "extraction_defect_breakdown_all_queries": dict(defect_cat.most_common()),
      "articles_without_usable_xml_text_skipped": info["b_docs_without_usable_xml_text"],
      "units_skipped_no_qualifying_window": info["b_units_skipped_no_window"]}
for key in ("recall_at_1", "recall_at_10"):
    A[key + "_wilson95"] = wilson(round(A[key] * nA), nA)
    k_ = round(B_[key] * nB); B_[key + "_wilson95"] = wilson(k_, nB)
non_retrieval_miss = sum(v for k, v in miss_cat.items() if not k.startswith("retrieval") and k != "not_in_pdf_text")
B_["unfindable_due_to_extraction_or_chunking"] = non_retrieval_miss / nB
B_["unfindable_due_to_extraction_or_chunking_wilson95"] = wilson(non_retrieval_miss, nB)

# ---------------- corpus-level unsearchable share ----------------
nd = len(manifest)
nt = [k for k in manifest if no_text(k)]
gd = [k for k in manifest if garbled_doc(k)]
chars = [p["chars"] for p in pages]
corpus = {
    "pdfs": nd, "pages": len(pages), "passages_indexed": idx_stats["passages_indexed"],
    "index_size_bytes": idx_stats["index_size_bytes"],
    "pdf_bytes": sum(m["pdf_bytes"] for m in manifest.values()),
    "articles_no_text_layer": len(nt), "articles_garbled_encoding": len(gd),
    "articles_effectively_unsearchable": len(nt) + len(gd),
    "articles_effectively_unsearchable_share": (len(nt) + len(gd)) / nd,
    "articles_effectively_unsearchable_wilson95": wilson(len(nt) + len(gd), nd),
    "historical_ocr_flag_in_metadata": sum(1 for m in manifest.values() if m.get("is_historical_ocr")),
    "pages_lt_50_chars": sum(c < 50 for c in chars), "pages_lt_200_chars": sum(c < 200 for c in chars),
    "pages_lt_500_chars": sum(c < 500 for c in chars),
}
cpp = {"percentiles": {f"p{q}": round(pct(chars, q / 100)) for q in (1, 5, 10, 25, 50, 75, 90, 99)},
       "mean": round(sum(chars) / len(chars)), "pages": len(chars)}
edges = [0, 1, 50, 200, 500, 1000, 2000, 3000, 4000, 5000, 6000, 8000, 10**9]
hist = [{"lo": edges[i], "hi": edges[i + 1], "pages": sum(edges[i] <= c < edges[i + 1] for c in chars)}
        for i in range(len(edges) - 1)]
cpp["histogram"] = hist

metrics = {"corpus": corpus, "eval_a_passage_phrase": A, "eval_b_publisher_xml_phrase": B_,
           "chars_per_page": cpp}
json.dump(metrics, open(os.path.join(OUT, "metrics.json"), "w"), indent=1)

def wcsv(name, rows):
    with open(os.path.join(OUT, name), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
wcsv("eval_a.csv", a_rows)
wcsv("eval_b.csv", b_rows)
wcsv("chars_per_page_hist.csv", hist)
wcsv("articles.csv", [{"key": k, "pmcid": manifest[k]["pmcid"], "license": manifest[k].get("license"),
                        "pages": v["pages"], "chars_per_page": round(v["chars_per_page"]),
                        "recognisable_word_share": round(v["recognisable"], 3),
                        "no_text_layer": no_text(k), "garbled_encoding": garbled_doc(k)}
                       for k, v in sorted(doc_q.items())])

# ---------------- charts ----------------
import matplotlib; matplotlib.use("Agg")
import pymupdf; pymupdf_version = pymupdf.VersionBind
import matplotlib.pyplot as plt
BLUE, INK, INK2, GRID = "#257de0", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK, "axes.edgecolor": GRID})
NAMES = {
 "retrieval:genuine": "Genuine retrieval failure", "retrieval:duplicate": "Retrieval: duplicate text",
 "chunk_boundary:page_break": "Chunk boundary (page break)", "chunk_boundary:within_page": "Chunk boundary (within page)",
 "garbled:ligature_or_unicode": "Garbled: ligature / Unicode", "garbled:line_end_hyphenation": "Garbled: line-end hyphenation",
 "garbled:spacing": "Garbled: spacing lost/added", "garbled:encoding": "Garbled: broken encoding",
 "garbled:encoding_partial": "Garbled: broken font encoding (page)",
 "garbled:glyph_substituted_or_dropped": "Garbled: glyph substituted/dropped (β→b)",
 "table_figure:table_row": "Table text flattened", "table_figure:caption": "Figure/table caption",
 "inserted_text": "Headers/footers/line nos. inserted", "column_order": "Reading order / column interleaving",
 "no_text_layer": "No text layer", "not_in_pdf_text": "Text not in PDF text layer"}

def bar(counter, title, sub, fname):
    if not counter: return
    items = sorted(counter.items(), key=lambda kv: kv[1])
    labels = [NAMES.get(k, k) for k, _ in items]; vals = [v for _, v in items]
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(items) + 1.6), dpi=160)
    ax.barh(labels, vals, color=BLUE, height=0.62, edgecolor="white", linewidth=2)
    for y, v in enumerate(vals):
        ax.text(v + max(vals) * 0.01, y, str(v), va="center", color=INK, fontsize=10)
    ax.set_xlim(0, max(vals) * 1.12); ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("queries")
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold", color=INK)
    ax.set_title(sub, loc="left", fontsize=10, color=INK2)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, fname)); plt.close(fig)

ORANGE = "#f47230"
def stacked(title, sub, fname):
    cats = set(miss_cat) | set(defect_cat)
    missed = {c: miss_cat.get(c, 0) for c in cats}
    found = {c: sum(1 for r in b_rows if r["category"] == c and r["found_at_10"] and not r["phrase_intact_in_one_passage"]) for c in cats}
    items = sorted(cats, key=lambda c: (missed[c] + found[c], missed[c]))
    labels = [NAMES.get(c, c) for c in items]
    m = [missed[c] for c in items]; f = [found[c] for c in items]
    fig, ax = plt.subplots(figsize=(9.5, 0.44 * len(items) + 2.0), dpi=160)
    ax.barh(labels, m, color=BLUE, height=0.62, edgecolor="white", linewidth=2, label="Not found in top 10")
    ax.barh(labels, f, left=m, color=ORANGE, height=0.62, edgecolor="white", linewidth=2,
            label="Text damaged, but BM25 still found it")
    top = max(a + b for a, b in zip(m, f))
    for y, (a, b) in enumerate(zip(m, f)):
        ax.text(a + b + top * 0.01, y, f"{a + b}" + (f"  ({a} not found)" if a else ""), va="center", color=INK, fontsize=9.5)
    ax.set_xlim(0, top * 1.28); ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    for s_ in ("top", "right", "left"): ax.spines[s_].set_visible(False)
    ax.tick_params(axis="y", length=0); ax.set_xlabel(f"queries (of {nB:,})")
    ax.legend(loc="lower right", frameon=False, fontsize=9.5)
    fig.suptitle(title, x=0.01, y=0.985, ha="left", fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, 1 - 0.62 / fig.get_size_inches()[1], sub, ha="left", fontsize=9.5, color=INK2)
    fig.text(0.01, 0.012, "Automatic labels. Manual review of all 10 misses kept 6 and re-labelled 4 "
             "(see results/manual_review_misses.csv).", ha="left", fontsize=8.5, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1 - 0.72 / fig.get_size_inches()[1]))
    fig.savefig(os.path.join(OUT, fname)); plt.close(fig)

stacked(f"{nB - exact_in_passage_n} of {nB:,} quotes did not survive PDF extraction intact; {B_['misses_at_10']} were not found",
        f"Eval B: 10-word phrases from the publisher's XML, searched with BM25 over passages from {nd:,} PMC PDFs (PyMuPDF {pymupdf_version})",
        "failure_categories.png")

fig, ax = plt.subplots(figsize=(9, 3.8), dpi=160)
lab = [f"{h['lo']}–{h['hi'] if h['hi'] < 10**9 else ''}".replace("0–1", "0") for h in hist]
lab = ["0" if h["lo"] == 0 else (f"{h['lo']:,}+" if h["hi"] >= 10**9 else f"{h['lo']:,}–{h['hi']-1:,}") for h in hist]
ax.bar(range(len(hist)), [h["pages"] for h in hist], color=BLUE, width=0.8, edgecolor="white", linewidth=2)
ax.set_xticks(range(len(hist))); ax.set_xticklabels(lab, rotation=35, ha="right", fontsize=9)
for i, h in enumerate(hist):
    ax.text(i, h["pages"], f"{h['pages']:,}", ha="center", va="bottom", fontsize=8, color=INK)
ax.yaxis.grid(True, color=GRID); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.set_ylabel("pages"); ax.set_xlabel("non-whitespace characters extracted per page")
fig.suptitle(f"Characters extracted per page ({len(chars):,} pages, {nd:,} PDFs)", x=0.01, ha="left",
             fontsize=13, fontweight="bold", color=INK)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "chars_per_page.png")); plt.close(fig)

print(json.dumps({"A": {k: v for k, v in A.items()}, "B": B_, "corpus": corpus, "cpp": cpp["percentiles"]}, indent=1))
