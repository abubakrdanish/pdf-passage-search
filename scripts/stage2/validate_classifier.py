"""Run the frozen classifier on the held-out 50 and compare with the manual
labels written before it was run (results/stage2/review/heldout_manual_labels.csv).
Writes results/stage2/classifier_validation.json and .csv."""
import csv, hashlib, json, os, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import classifier as C

frozen = open("results/stage2/classifier.sha256").read().split()[0]
actual = hashlib.sha256(open(os.path.join(os.path.dirname(__file__), "classifier.py"), "rb").read()).hexdigest()
assert frozen == actual, "classifier changed since it was frozen"

DP = {}
for l in open("data/build/passages.jsonl"):
    p = json.loads(l); DP.setdefault(p["key"], []).append(p)
pages = {}
for l in open("data/build/pages.jsonl"):
    p = json.loads(l); pages.setdefault(p["key"], []).append(p["chars"])
vocab = set()
for d in map(json.loads, open("data/build/gt_units.jsonl")):
    for u in d["units"]: vocab.update(t for t in C.raw_toks(C.nfkc(u["text"])) if t.isalpha() and len(t) >= 3)
keys = {r["key"]: r for r in csv.DictReader(open("results/stage2/review/heldout_keys.csv"))}
rows = []
for m in csv.DictReader(open("results/stage2/review/heldout_manual_labels.csv")):
    r = keys[m["key"]]; pc = pages[m["key"]]
    auto = C.classify(r["phrase"], r["unit_type"], DP[m["key"]], sum(pc) / len(pc), vocab)
    rows.append({**m, "auto_category": auto, "agree": auto == m["manual_category"]})
per = defaultdict(lambda: {"manual_n": 0, "auto_n": 0, "agree": 0})
for r in rows:
    per[r["manual_category"]]["manual_n"] += 1; per[r["auto_category"]]["auto_n"] += 1
    if r["agree"]: per[r["manual_category"]]["agree"] += 1
out = {"classifier_sha256": frozen, "n": len(rows), "agree": sum(r["agree"] for r in rows),
       "per_category": {k: {**v, "recall": round(v["agree"] / v["manual_n"], 3) if v["manual_n"] else None,
                            "precision": round(v["agree"] / v["auto_n"], 3) if v["auto_n"] else None} for k, v in sorted(per.items())},
       "confusion": dict(Counter(f"{r['manual_category']} -> {r['auto_category']}" for r in rows if not r["agree"]))}
json.dump(out, open("results/stage2/classifier_validation.json", "w"), indent=1)
with open("results/stage2/classifier_validation.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(json.dumps(out, indent=1))
