"""Known-item retrieval evaluation. Two variants, same phrase rule.

Eval A (as specified): sample 1,000 indexed passages uniformly at random,
  take a phrase from the passage text itself, query it, find the rank of
  that exact passage id. Tests indexing + chunk integrity + BM25 ranking.

Eval B (independent ground truth): sample 1,000 articles uniformly at random,
  take a phrase from the publisher's JATS XML for that article (not from the
  PDF), query the PDF-derived index, find the rank of the first passage from
  the same article. Tests extraction + chunking + indexing + ranking.

PHRASE RULE (both): split the source text on whitespace. Consider every
  window of exactly 10 consecutive tokens, in random order. Accept the first
  window in which >= 5 tokens, after stripping leading/trailing punctuation,
  are purely alphabetic with >= 4 letters (a "content word" filter so the
  phrase is not mostly numbers, symbols or stopwords). No corpus-frequency
  distinctiveness filter is applied. B only: windows that span a citation,
  formula or alt-text in the XML are rejected, because the XML spells these
  differently from the printed PDF. If no window passes, the unit is skipped
  and another is drawn (skips are counted).
  B only: within an article, units (paragraphs, captions, table rows) with
  >= 10 tokens are drawn with probability proportional to their number of
  10-token windows, i.e. uniform over word positions.

QUERY: {"match": {"text": phrase}} (BM25, OR of terms), top 100.
"""
import json, os, random, re, sys
from opensearchpy import OpenSearch

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
INDEX = os.environ.get("PPS_INDEX", "pmc_passages")
N, W, SEED = int(os.environ.get("PPS_N", 1000)), 10, 20261202
B = os.path.join(DATA, "build")
os_ = OpenSearch("http://localhost:9200", timeout=60)
ALPHA4 = re.compile(r"^[^\W\d_]{4,}$")
PUNCT = "\"'()[]{},.;:!?“”‘’«»"


def pick_window(tokens, rng):
    if len(tokens) < W: return None
    starts = list(range(len(tokens) - W + 1)); rng.shuffle(starts)
    for s in starts:
        win = tokens[s:s + W]
        if "§" in win: continue  # spans a citation, formula or alt-text (see 02_extract)
        if sum(1 for t in win if ALPHA4.match(t.strip(PUNCT))) >= 5:
            return " ".join(win), s
    return None


def search(q):
    r = os_.search(index=INDEX, body={"size": 100, "_source": ["key", "page"],
                                      "query": {"match": {"text": q}}})
    return [(h["_id"], h["_source"]["key"], h["_source"]["page"]) for h in r["hits"]["hits"]]


def eval_a():
    rng = random.Random(SEED)
    ids = []
    with open(os.path.join(B, "passages.jsonl")) as fh:
        for line in fh:
            p = json.loads(line); ids.append((p["id"], p["text"]))
    ids.sort()  # sample must not depend on file order
    order = list(range(len(ids))); rng.shuffle(order)
    out, skipped = [], 0
    for i in order:
        if len(out) == N: break
        pid, text = ids[i]
        w = pick_window(text.split(), rng)
        if not w: skipped += 1; continue
        phrase, start = w
        hits = search(phrase)
        rank = next((r for r, h in enumerate(hits, 1) if h[0] == pid), None)
        out.append({"pid": pid, "phrase": phrase, "rank": rank, "top": [h[0] for h in hits]})
    return out, skipped, len(ids)


def eval_b():
    rng = random.Random(SEED + 1)
    docs = [json.loads(l) for l in open(os.path.join(B, "gt_units.jsonl"))]
    docs.sort(key=lambda d: d["key"]); rng.shuffle(docs)
    out, skipped_units, no_units = [], 0, 0
    for d in docs:
        if len(out) == N: break
        units = [u for u in d["units"] if len(u["text"].split()) >= W]
        if not units: no_units += 1; continue
        weights = [len(u["text"].split()) - W + 1 for u in units]
        got = None
        for _ in range(50):
            u = rng.choices(units, weights)[0]
            w = pick_window(u["text"].split(), rng)
            if w: got = (u, w); break
            skipped_units += 1
        if not got: no_units += 1; continue
        u, (phrase, start) = got
        hits = search(phrase)
        rank = next((r for r, h in enumerate(hits, 1) if h[1] == d["key"]), None)
        hit = hits[rank - 1] if rank else None
        out.append({"key": d["key"], "unit_type": u["type"], "phrase": phrase, "rank": rank,
                    "hit_pid": hit[0] if hit else None, "top": [h[0] for h in hits]})
    return out, skipped_units, no_units, len(docs)


if __name__ == "__main__":
    a, a_skip, n_pass = eval_a()
    with open(os.path.join(B, "eval_a.jsonl"), "w") as fh:
        for r in a: fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    b, b_skip, b_nounits, n_docs = eval_b()
    with open(os.path.join(B, "eval_b.jsonl"), "w") as fh:
        for r in b: fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    info = {"a_queries": len(a), "a_passages_skipped_no_window": a_skip, "a_population": n_pass,
            "b_queries": len(b), "b_units_skipped_no_window": b_skip,
            "b_docs_without_usable_xml_text": b_nounits, "b_population_docs": n_docs}
    json.dump(info, open(os.path.join(B, "eval_info.json"), "w"), indent=1)
    print(json.dumps(info))
