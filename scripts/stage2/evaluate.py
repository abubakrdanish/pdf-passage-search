"""Stage 2: evaluate every extraction configuration on the fixed Eval B ground truth.

  python -I scripts/stage2/evaluate.py

Per configuration (full corpus for all but Docling; a 300-article subsample arm
for ALL configurations including Docling):
  * one OpenSearch index with stage 1's mapping (copied from pmc_passages,
    which is not touched): pmc_s2_<config> / pmc_s2sub_<config>
  * every Eval B phrase classified by the FROZEN classifier (hash checked)
  * non-intact rate = share of phrases not "intact" (primary metric)
  * Recall@1/@10, MRR@100: exact BM25 `match`, hit = same article and >= 80% of
    phrase tokens in the passage (stage 1 rule)
  * characters per page: percentiles, < 50 / < 200 / < 500, zero-character pages
  * paired bootstrap (10,000) of differences from pymupdf_default
  * per-phrase transitions intact <-> not intact against pymupdf_default
Writes results/stage2/ (new files only).
"""
import csv, hashlib, json, os, re, sys
from collections import Counter
import numpy as np
from opensearchpy import OpenSearch, helpers
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import classifier as C

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "results", "stage2")
S2 = os.path.join(ROOT, "data", "stage2")
os_ = OpenSearch("http://localhost:9200", timeout=300)
FULL = ["pymupdf_default", "pymupdf_dehyph", "pymupdf_fold", "pymupdf_dehyph_fold", "pymupdf_sort", "pdfplumber", "pdfminer"]
SUB = FULL + ["docling"]
VERSIONS = {"pymupdf_default": "PyMuPDF 2.2", "pymupdf_dehyph": "PyMuPDF 2.2", "pymupdf_fold": "PyMuPDF 2.2",
            "pymupdf_dehyph_fold": "PyMuPDF 2.2", "pymupdf_sort": "PyMuPDF 2.2", "pdfplumber": "pdfplumber 0.11.11",
            "pdfminer": "pdfminer.six 20260107", "docling": "Docling 2.155.0"}

frozen = open(os.path.join(OUT, "classifier.sha256")).read().split()[0]
assert frozen == hashlib.sha256(open(os.path.join(os.path.dirname(__file__), "classifier.py"), "rb").read()).hexdigest(), \
    "classifier changed since it was frozen"

evalb = [json.loads(l) for l in open(os.path.join(ROOT, "data", "build", "eval_b.jsonl"))]
sub_keys = set(open(os.path.join(OUT, "docling_subsample_keys.txt")).read().split())
vocab = set()
for d in map(json.loads, open(os.path.join(ROOT, "data", "build", "gt_units.jsonl"))):
    for u in d["units"]: vocab.update(t for t in C.raw_toks(C.nfkc(u["text"])) if t.isalpha() and len(t) >= 3)
mapping = os_.indices.get_mapping(index="pmc_passages")["pmc_passages"]["mappings"]

def load(cfg, keys=None):
    P, pages = {}, []
    for l in open(os.path.join(S2, cfg, "passages.jsonl")):
        p = json.loads(l)
        if keys is None or p["key"] in keys: P.setdefault(p["key"], []).append(p)
    for l in open(os.path.join(S2, cfg, "pages.jsonl")):
        p = json.loads(l)
        if keys is None or p["key"] in keys: pages.append(p)
    return P, pages

def build_index(name, P):
    n = sum(len(v) for v in P.values())
    if os_.indices.exists(index=name):
        if os_.count(index=name)["count"] == n: return
        sys.exit(f"{name} exists with a different doc count; delete it yourself to rebuild")
    os_.indices.create(index=name, body={"settings": {"number_of_shards": 1, "number_of_replicas": 0,
                                                      "refresh_interval": "-1"}, "mappings": mapping})
    acts = ({"_index": name, "_id": p["id"], "_source": {k: v for k, v in p.items() if k != "id"}}
            for ps in P.values() for p in ps)
    helpers.bulk(os_, acts, chunk_size=2000, request_timeout=300)
    os_.indices.put_settings(index=name, body={"refresh_interval": "1s"}); os_.indices.refresh(index=name)
    os_.indices.forcemerge(index=name, max_num_segments=1, request_timeout=600)

def ranks(name, phrases, P):
    idx = {p["id"]: (k, Counter(C.raw_toks(p["text"]))) for k, ps in P.items() for p in ps}
    out = []
    for i in range(0, len(phrases), 100):
        batch = phrases[i:i + 100]; body = []
        for r in batch:
            body += [{"index": name}, {"size": 100, "_source": False, "query": {"match": {"text": r["phrase"]}}}]
        for r, res in zip(batch, os_.msearch(body=body)["responses"]):
            Pt = Counter(C.raw_toks(r["phrase"])); n = max(1, sum(Pt.values())); rank = None
            for j, h in enumerate(res["hits"]["hits"], 1):
                key, pt = idx[h["_id"]]
                if key == r["key"] and sum(min(c, pt[t]) for t, c in Pt.items()) / n >= 0.8: rank = j; break
            out.append(rank)
    return out

def cpp_stats(pages):
    ch = np.array([p["chars"] for p in pages]) if pages else np.array([0])
    q = lambda x: int(np.percentile(ch, x))
    return {"pages": len(pages), "zero": int((ch == 0).sum()), "lt_50": int((ch < 50).sum()), "lt_200": int((ch < 200).sum()),
            "lt_500": int((ch < 500).sum()), "p1": q(1), "p5": q(5), "p10": q(10), "p50": q(50), "p90": q(90), "mean": int(ch.mean())}

def evaluate(cfg, keys, prefix):
    P, pages = load(cfg, keys)
    name = f"{prefix}_{cfg}"; build_index(name, P)
    phr = [r for r in evalb if keys is None or r["key"] in keys]
    by_key = {}
    for p in pages: by_key.setdefault(p["key"], []).append(p["chars"])
    cats = [C.classify(r["phrase"], r["unit_type"], P.get(r["key"], []),
                       (sum(by_key[r["key"]]) / len(by_key[r["key"]])) if by_key.get(r["key"]) else 0, vocab) for r in phr]
    rk = ranks(name, phr, P)
    return {"cats": cats, "ranks": rk, "cpp": cpp_stats(pages), "n_passages": sum(len(v) for v in P.values()),
            "index_bytes": os_.indices.stats(index=name)["indices"][name]["primaries"]["store"]["size_in_bytes"]}

def summary(res, n):
    cats, rk = res["cats"], res["ranks"]
    ni = sum(c != "intact" for c in cats)
    return {"phrases": n, "not_intact": ni, "not_intact_rate": round(ni / n, 4),
            "breakdown": dict(Counter(c for c in cats if c != "intact").most_common()),
            "recall_at_1": round(sum(1 for x in rk if x == 1) / n, 4),
            "recall_at_10": round(sum(1 for x in rk if x and x <= 10) / n, 4),
            "mrr_at_100": round(sum(1 / x for x in rk if x) / n, 4),
            "chars_per_page": res["cpp"], "passages": res["n_passages"], "index_bytes": res["index_bytes"]}

def vecs(res):
    rk = res["ranks"]
    return {"not_intact_rate": np.array([c != "intact" for c in res["cats"]], float),
            "recall_at_1": np.array([x == 1 for x in rk], float),
            "recall_at_10": np.array([bool(x) and x <= 10 for x in rk], float),
            "mrr_at_100": np.array([1 / x if x else 0 for x in rk], float)}

def boot(a, b, B=10000, seed=1):
    rng = np.random.default_rng(seed); d = b - a; n = len(d)
    sims = d[rng.integers(0, n, size=(B, n))].mean(axis=1)
    return [round(float(d.mean()), 4), round(float(np.percentile(sims, 2.5)), 4), round(float(np.percentile(sims, 97.5)), 4)]

out = {"classifier_sha256": frozen, "full": {}, "subsample": {}, "vs_baseline_full": {}, "vs_baseline_subsample": {},
       "transitions_full": {}, "transitions_subsample": {}}
per_phrase = {}
for arm, cfgs, keys, prefix in (("full", FULL, None, "pmc_s2"), ("subsample", SUB, sub_keys, "pmc_s2sub")):
    res = {}
    for cfg in cfgs:
        if not os.path.exists(os.path.join(S2, cfg, "passages.jsonl")):
            print(f"skip {cfg}: not extracted"); continue
        res[cfg] = evaluate(cfg, keys, prefix)
        n = len(res[cfg]["cats"])
        t = json.load(open(os.path.join(S2, cfg, "timing.json")))
        out[arm][cfg] = {"library": VERSIONS[cfg], **summary(res[cfg], n), "extraction": t}
        print(f"[{arm}] {cfg:22s} not intact {out[arm][cfg]['not_intact']}/{n}  R@10 {out[arm][cfg]['recall_at_10']}", flush=True)
    base = vecs(res["pymupdf_default"])
    for cfg in res:
        if cfg == "pymupdf_default": continue
        v = vecs(res[cfg])
        out[f"vs_baseline_{arm}"][cfg] = {k: boot(base[k], v[k]) for k in base}
        a = [c != "intact" for c in res["pymupdf_default"]["cats"]]; b = [c != "intact" for c in res[cfg]["cats"]]
        out[f"transitions_{arm}"][cfg] = {"repaired": sum(x and not y for x, y in zip(a, b)),
                                          "introduced": sum(y and not x for x, y in zip(a, b)),
                                          "net_repaired": sum(x and not y for x, y in zip(a, b)) - sum(y and not x for x, y in zip(a, b))}
    phr = [r for r in evalb if keys is None or r["key"] in keys]
    with open(os.path.join(OUT, f"per_phrase_{arm}.csv"), "w", newline="") as fh:
        w = csv.writer(fh); cols = list(res)
        w.writerow(["key", "unit_type", "phrase"] + [f"{c}:category" for c in cols] + [f"{c}:rank" for c in cols])
        for i, r in enumerate(phr):
            w.writerow([r["key"], r["unit_type"], r["phrase"]] + [res[c]["cats"][i] for c in cols] + [res[c]["ranks"][i] or "" for c in cols])
json.dump(out, open(os.path.join(OUT, "comparison.json"), "w"), indent=1)
print("wrote results/stage2/comparison.json")
