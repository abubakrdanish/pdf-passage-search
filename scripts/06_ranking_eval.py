"""Stage 3: ranking configurations measured on the published Eval B phrases.

Ground truth and hit rule are exactly those of Eval B (scripts/04_eval.py and
scripts/05_analyze.py, unchanged): the same 1,000 phrases from
data/build/eval_b.jsonl, and a hit is a passage from the same article that
contains >= 80% of the phrase's tokens. Rank is taken in the top 100.

Configurations
  1  baseline        exact BM25 `match`, pmc_passages (as published)
  2  always_fuzzy    `match` with fuzziness AUTO, prefix_length 1 (stage 2 as shipped)
  3  fallback        per-term fuzzy fallback, FUZZY_FALLBACK_MIN_HITS (shipped now)
  4  fallback+q      3, then BM25 x quality_weight on pmc_passages_q (shipped now)
  extra rows, not part of the four:
  3-literal          query-level fallback, the instruction read literally: the
                     whole query goes fuzzy only if the exact query returns fewer
                     than FUZZY_FALLBACK_MIN_HITS hits
  baseline+q         1 with the quality weight (isolates the weighting)
  fallback+q strong  4 with a 3x stronger weight, 0.70-1.00 (sensitivity)

Uncertainty: paired bootstrap over the 1,000 queries (10,000 resamples), 95%
interval on each difference. A difference whose interval contains 0 is
reported as no detectable difference.

Writes results/ranking/ (new files only; earlier results are not touched).
"""
import csv, json, os, random, re, sys
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "search"))
import search as S

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
OUT = os.path.join("results", "ranking")
os.makedirs(OUT, exist_ok=True)
TOK = re.compile(r"\w+")
raw_toks = lambda s: TOK.findall(s.lower())
T = S.FUZZY_FALLBACK_MIN_HITS

passages = {}
for line in open(os.path.join(DATA, "build", "passages.jsonl")):
    p = json.loads(line); passages[p["id"]] = (p["key"], Counter(raw_toks(p["text"])))
evalb = [json.loads(l) for l in open(os.path.join(DATA, "build", "eval_b.jsonl"))]

def strong(query):
    return {"function_score": {"query": query, "script_score": {"script": {
        "source": "1.0 - 3.0 * (1.0 - doc['quality_weight'].value)"}}, "boost_mode": "multiply"}}

def literal(q):
    n = S.os_.count(index=S.INDEX, body={"query": {"match": {"text": q}}})["count"]
    return ({"match": {"text": {"query": q, **S.FUZZ}}}, True) if n < T else ({"match": {"text": q}}, False)

CONFIGS = {
    "1 baseline (exact BM25, published)": lambda q: (S.INDEX, {"match": {"text": q}}, False),
    "2 always fuzzy (stage 2 as shipped)": lambda q: (S.INDEX, {"match": {"text": {"query": q, **S.FUZZ}}}, True),
    "3 fuzzy as per-term fallback": lambda q: (lambda qe: (S.INDEX, qe[0], bool(qe[1])))(S.fallback_query(q, True)),
    "4 fallback + quality weighting": lambda q: (lambda qe: (S.QUALITY_INDEX, S.quality_weighted(qe[0]), bool(qe[1])))(S.fallback_query(q, True)),
    "x 3-literal: query-level fallback": lambda q: (lambda qe: (S.INDEX, qe[0], qe[1]))(literal(q)),
    "x baseline + quality weighting": lambda q: (S.QUALITY_INDEX, S.quality_weighted({"match": {"text": q}}), False),
    "x fallback + strong weighting (0.70-1.00)": lambda q: (lambda qe: (S.QUALITY_INDEX, strong(qe[0]), bool(qe[1])))(S.fallback_query(q, True)),
}

def rank_of(r, ids):
    P = Counter(raw_toks(r["phrase"])); n = max(1, sum(P.values()))
    for i, pid in enumerate(ids, 1):
        key, pt = passages[pid]
        if key == r["key"] and sum(min(c, pt[t]) for t, c in P.items()) / n >= 0.8:
            return i
    return None

ranks, expanded_n = {}, {}
for name, fn in CONFIGS.items():
    rs, ex = [], 0
    for r in evalb:
        index, query, expanded = fn(r["phrase"])
        ex += bool(expanded)
        res = S.os_.search(index=index, body={"size": 100, "_source": False, "query": query})
        rs.append(rank_of(r, [h["_id"] for h in res["hits"]["hits"]]))
    ranks[name], expanded_n[name] = rs, ex
    print(f"{name:44s} done", flush=True)

def metrics(rs):
    n = len(rs)
    return {"recall_at_1": sum(1 for x in rs if x == 1) / n, "recall_at_10": sum(1 for x in rs if x and x <= 10) / n,
            "mrr_at_100": sum(1 / x for x in rs if x) / n}

def per_query(rs):
    return {"recall_at_1": [1.0 if x == 1 else 0.0 for x in rs], "recall_at_10": [1.0 if x and x <= 10 else 0.0 for x in rs],
            "mrr_at_100": [1 / x if x else 0.0 for x in rs]}

def boot_diff(a, b, B=10000, seed=1):
    """Paired bootstrap of mean(b) - mean(a) over queries; returns point, 2.5%, 97.5%."""
    rng = random.Random(seed); n = len(a); d = [y - x for x, y in zip(a, b)]
    pt = sum(d) / n; sims = []
    for _ in range(B):
        sims.append(sum(d[rng.randrange(n)] for _ in range(n)) / n)
    sims.sort()
    return round(pt, 4), round(sims[int(0.025 * B)], 4), round(sims[int(0.975 * B) - 1], 4)

names = list(CONFIGS)
table = {n: {**{k: round(v, 4) for k, v in metrics(ranks[n]).items()},
             "queries": len(evalb), "queries_with_fuzzy_expansion": expanded_n[n]} for n in names}
pairs = [(names[0], names[1]), (names[0], names[2]), (names[2], names[3]), (names[0], names[4]),
         (names[0], names[5]), (names[2], names[6])]
diffs = {}
for a, b in pairs:
    pa, pb = per_query(ranks[a]), per_query(ranks[b])
    changed = sum(1 for x, y in zip(ranks[a], ranks[b]) if x != y)
    better = sum(1 for x, y in zip(ranks[a], ranks[b]) if (y or 999) < (x or 999))
    worse = sum(1 for x, y in zip(ranks[a], ranks[b]) if (y or 999) > (x or 999))
    diffs[f"{b}  minus  {a}"] = {"queries_rank_changed": changed, "improved": better, "worsened": worse,
                                 **{k: boot_diff(pa[k], pb[k]) for k in pa}}

out = {"queries": len(evalb), "hit_rule": "same article and >= 80% of phrase tokens, top 100",
       "fuzzy_fallback_min_hits": T, "table": table, "paired_bootstrap_95": diffs,
       "published_check": {"recall_at_1": 0.951, "recall_at_10": 0.99, "mrr_at_100": 0.9666575091575091}}
json.dump(out, open(os.path.join(OUT, "eval_ranking.json"), "w"), indent=1)
with open(os.path.join(OUT, "eval_ranking_ranks.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["key", "phrase"] + names)
    for i, r in enumerate(evalb):
        w.writerow([r["key"], r["phrase"]] + [ranks[n][i] or "" for n in names])
print(json.dumps({"table": table, "diffs": diffs}, indent=1))
