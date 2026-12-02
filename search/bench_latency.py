"""Latency of the search-as-you-type and full-search paths, fuzziness on/off.

Queries: 300 realistic inputs drawn with a fixed seed from the corpus's own
passages. Pick a random passage, start at a random word of 4+ letters, take
1-3 consecutive words. For the suggestion path the last word is cut at a random
length (>= 2 letters), as if mid-keystroke. The full-search path uses the same
words uncut.

300 *different* queries (same generator) warm the index first; the measured
300 are then run once each, so no measured query has been seen before. This
keeps OpenSearch's request cache (which serves repeated size-0 requests, such
as the did-you-mean suggester) from flattering the numbers.
Two numbers per query:
  opensearch_ms  OpenSearch's own `took` (summed when the path makes two calls)
  server_ms      wall time of the server function (Python + HTTP to OpenSearch
                 + JSON), i.e. what the web page waits for, minus the browser hop

Writes search/latency.json. Read-only against both indexes.
"""
import json, os, random, re, statistics, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import search as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, SEED = 300, 20261203
S.load_quality()

passages = [json.loads(l)["text"] for l in open(os.path.join(ROOT, "data", "build", "passages.jsonl"))]
rng = random.Random(SEED)
WORD = re.compile(r"^[A-Za-z][A-Za-z-]{3,}$")
prefixes, fulls = [], []
while len(prefixes) < 2 * N:
    words = rng.choice(passages).split()
    starts = [i for i, w in enumerate(words) if WORD.match(w.strip(".,;:()[]"))]
    if not starts: continue
    i = rng.choice(starts); k = rng.choice([1, 1, 2, 2, 3])
    ws = [w.strip(".,;:()[]\"'") for w in words[i:i + k]]
    ws = [w for w in ws if w]
    if not ws: continue
    last = ws[-1]
    cut = rng.randint(2, len(last)) if len(last) > 2 else len(last)
    prefixes.append(" ".join(ws[:-1] + [last[:cut]]))
    fulls.append(" ".join(ws))

keys_all = sorted({json.loads(l)["key"] for l in open(os.path.join(ROOT, "data", "build", "pages.jsonl"))})
ARTICLE_KEYS = rng.sample(keys_all, 2 * N)

def pct(xs, q):
    xs = sorted(xs); i = (len(xs) - 1) * q; lo = int(i)
    return xs[lo] if lo + 1 >= len(xs) else xs[lo] + (xs[lo + 1] - xs[lo]) * (i - lo)

def summarise(rows):
    out = {}
    for k in ("opensearch_ms", "server_ms"):
        v = [r[k] for r in rows]
        out[k] = {"p50": round(pct(v, .5), 1), "p95": round(pct(v, .95), 1), "max": round(max(v), 1),
                  "mean": round(statistics.mean(v), 1)}
    out["share_under_100ms_server"] = round(sum(r["server_ms"] < 100 for r in rows) / len(rows), 3)
    return out

def run(fn, qs):
    for q in qs[N:]: fn(q)                        # warm-up on different queries
    rows = []
    for q in qs[:N]:
        t0 = time.perf_counter(); os_ms = fn(q)
        rows.append({"opensearch_ms": os_ms, "server_ms": (time.perf_counter() - t0) * 1000})
    return rows

def os_search(index, body):
    return S.os_.search(index=index, body=body)["took"]

configs = {
    # paths exactly as the page calls them
    "suggest (as shipped), fuzzy on":  (lambda q: S.suggest(q, fuzzy=True)["took_ms"], prefixes),
    "suggest (as shipped), fuzzy off": (lambda q: S.suggest(q, fuzzy=False)["took_ms"], prefixes),
    "full search, fuzzy on":           (lambda q: S.full_search(q, fuzzy=True)["took_ms"], fulls),
    "full search, fuzzy off":          (lambda q: S.full_search(q, fuzzy=False)["took_ms"], fulls),
    # components, to see where the cost is
    "browse one article (filter + page order)": (lambda k: S.full_search("", key=k)["took_ms"], ARTICLE_KEYS),
    "component: title completion, fuzzy on":  (lambda q: os_search(S.TITLES, S.title_suggest_body(q, True)), prefixes),
    "component: title completion, fuzzy off": (lambda q: os_search(S.TITLES, S.title_suggest_body(q, False)), prefixes),
    "component: passage prefix top-3, fuzzy on":  (lambda q: os_search(S.INDEX, {"size": 3, "_source": False, "query": S.passage_query(q, True, True)}), prefixes),
    "component: passage prefix top-3, fuzzy off": (lambda q: os_search(S.INDEX, {"size": 3, "_source": False, "query": S.passage_query(q, False, True)}), prefixes),
    "component: did-you-mean (phrase suggester)": (lambda q: os_search(S.INDEX, S.dym_body(q)), prefixes),
    "component: passage match top-10, fuzzy on":  (lambda q: os_search(S.INDEX, {"size": 10, "_source": False, "query": S.passage_query(q, True, False)}), fulls),
    "component: passage match top-10, fuzzy off": (lambda q: os_search(S.INDEX, {"size": 10, "_source": False, "query": S.passage_query(q, False, False)}), fulls),
}
res = {}
for name, (fn, qs) in configs.items():
    res[name] = summarise(run(fn, qs))
    print(f"{name:48s} OS p50 {res[name]['opensearch_ms']['p50']:6.1f} p95 {res[name]['opensearch_ms']['p95']:6.1f} | "
          f"server p50 {res[name]['server_ms']['p50']:6.1f} p95 {res[name]['server_ms']['p95']:6.1f} max {res[name]['server_ms']['max']:6.1f}", flush=True)

st = S.os_.indices.stats(index=f"{S.INDEX},{S.TITLES}")["indices"]
sizes = {i: {"docs": st[i]["primaries"]["docs"]["count"], "store_bytes": st[i]["primaries"]["store"]["size_in_bytes"]} for i in st}
prefixes, fulls = prefixes[:N], fulls[:N]
lens = [len(p) for p in prefixes]
out = {"queries": N, "seed": SEED, "cache": "warm index, unseen queries (300 different warm-up queries per configuration)",
       "prefix_chars": {"min": min(lens), "p50": pct(lens, .5), "max": max(lens)},
       "words_per_query": {str(k): sum(1 for f in fulls if len(f.split()) == k) for k in (1, 2, 3)},
       "examples": prefixes[:12], "results": res, "index_sizes": sizes,
       "hardware": "Apple M4, 24 GB RAM; OpenSearch 3.1.0 in Docker, 4 GB heap"}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "latency.json"), "w"), indent=1)
print(json.dumps({"index_sizes": sizes, "prefix_chars": out["prefix_chars"], "examples": out["examples"]}, indent=1))
