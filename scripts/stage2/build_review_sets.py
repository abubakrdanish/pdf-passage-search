"""Stage 2: development and held-out review sets for the classifier.

Pool: the 213 baseline (stage 1, PyMuPDF default) Eval B phrases that are not
intact, from results/eval_b.csv (read-only).

  dev (seen)   every case looked at during stage 1: the 10 reviewed misses,
               the 25-case defect sample (random.seed(23)), and the 10 cases
               labelled glyph_substituted_or_dropped that were checked by eye
  dev (new)    30 more, random.Random(31)
  held-out     50 from what remains, random.Random(20261205) (pre-registered)

Review sheets show the evidence only: no classifier label. They go to
results/stage2/review/ (small text excerpts).
"""
import csv, json, os, random, re

OUT = os.path.join("results", "stage2", "review")
os.makedirs(OUT, exist_ok=True)
rows = list(csv.DictReader(open("results/eval_b.csv")))
pool = [r for r in rows if r["phrase_intact_in_one_passage"] == "False"]
assert len(pool) == 213, len(pool)

seen = {r["key"] for r in csv.DictReader(open("results/manual_review_misses.csv"))}
random.seed(23)
d = [r for r in rows if r["phrase_intact_in_one_passage"] == "False" and r["found_at_10"] == "True"]
seen |= {r["key"] for r in random.sample(d, 25)}
seen |= {r["key"] for r in rows if r["category"] == "garbled:glyph_substituted_or_dropped"}
rest = sorted([r for r in pool if r["key"] not in seen], key=lambda r: r["key"])
dev_new = random.Random(31).sample(rest, 30)
rest2 = sorted([r for r in rest if r not in dev_new], key=lambda r: r["key"])
held = random.Random(20261205).sample(rest2, 50)

DP = {}
for line in open("data/build/passages.jsonl"):
    p = json.loads(line); DP.setdefault(p["key"], []).append(p)
GT = {d["key"]: d["units"] for d in map(json.loads, open("data/build/gt_units.jsonl"))}
TOK = re.compile(r"\w+")

def sheet(r, i):
    ps = sorted(DP.get(r["key"], []), key=lambda p: (p["page"], p["chunk"]))
    words, marks = [], []
    for p in ps:
        marks.append((len(words), f"‖p{p['page']}c{p['chunk']}‖")); words += p["text"].split()
    P = set(TOK.findall(r["phrase"].lower())); best = (0, 0)
    for s in range(max(1, len(words) - 14)):
        sc = len(P & set(TOK.findall(" ".join(words[s:s + 14]).lower())))
        if sc > best[0]: best = (sc, s)
    s0, s1 = max(0, best[1] - 30), best[1] + 45
    mk = dict(marks); ctx = []
    for j in range(s0, min(s1, len(words))):
        if j in mk: ctx.append(mk[j])
        ctx.append(words[j])
    unit = next((u["text"] for u in GT.get(r["key"], []) if r["phrase"] in u["text"]), "")
    k = unit.find(r["phrase"]); uctx = unit[max(0, k - 150):k + len(r["phrase"]) + 150] if k >= 0 else ""
    return (f"### {i}. {r['key']}  unit={r['unit_type']}\nXML PHRASE: {r['phrase']}\nXML CONTEXT: …{uctx}…\n"
            f"PDF BEST REGION (overlap {best[0]}/{len(P)} tokens): {' '.join(ctx)}\n")

for name, sel in (("dev_new", dev_new), ("heldout", held)):
    with open(os.path.join(OUT, f"{name}_keys.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["key", "unit_type", "phrase"])
        for r in sel: w.writerow([r["key"], r["unit_type"], r["phrase"]])
    with open(os.path.join(OUT, f"{name}_sheet.md"), "w") as fh:
        fh.write(f"# {name}: evidence only, no classifier label\n\n" + "\n".join(sheet(r, i) for i, r in enumerate(sel, 1)))
print("pool", len(pool), "seen", len(seen & {r["key"] for r in pool}), "dev_new", len(dev_new), "heldout", len(held))
