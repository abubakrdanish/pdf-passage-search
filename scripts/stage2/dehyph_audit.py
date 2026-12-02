"""Stage 2, exploratory (pre-registered): does de-hyphenation destroy real hyphens?

Every line-end hyphen that PyMuPDF's de-hyphenation joins (a line ending in -,
U+00AD, U+2010 or U+2011 followed by another line in the same block) is
checked against the article's own publisher XML text:
  correct join   the XML has the joined form ("transcription") and not the
                 hyphenated one
  wrong join     the XML has the hyphenated form ("co-operate") and not the
                 joined one: de-hyphenation destroys a real hyphen
  both / neither ambiguous, or the word is not in the XML (references, tables)
Soft hyphens (U+00AD) are discretionary by definition, so they are reported separately.
Writes results/stage2/dehyph_audit.json and dehyph_wrong_joins_sample.csv.
"""
import csv, json, os, random, re
from collections import Counter
import pymupdf
pymupdf.TOOLS.mupdf_display_errors(False); pymupdf.TOOLS.mupdf_display_warnings(False)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAIR = re.compile(r"(\w+)([-­‐‑])\n(\w+)")
gt = {d["key"]: " ".join(u["text"] for u in d["units"]).lower()
      for d in map(json.loads, open(os.path.join(ROOT, "data", "build", "gt_units.jsonl")))}
keys = [json.loads(l)["key"] for l in open(os.path.join(ROOT, "data", "manifest.jsonl")) if '"ok"' in l]
cnt = Counter(); by_char = Counter(); wrong = []
for k in keys:
    xml = gt.get(k, "")
    if not xml: continue
    xml_hyph = re.sub(r"[‐‑‒–]", "-", xml)
    with pymupdf.open(os.path.join(ROOT, "data", "raw", k, k + ".pdf")) as doc:
        for page in doc:
            for b in page.get_text("blocks"):
                if b[6] != 0: continue
                for m in PAIR.finditer(b[4]):
                    left, ch, right = m.group(1).lower(), m.group(2), m.group(3).lower()
                    joined = re.search(r"\b" + re.escape(left + right) + r"\b", xml) is not None
                    hyph = re.search(r"\b" + re.escape(left) + r"-" + re.escape(right) + r"\b", xml_hyph) is not None
                    v = "both" if joined and hyph else "correct_join" if joined else "wrong_join" if hyph else "neither"
                    kind = "soft_hyphen" if ch == "­" else "hyphen"
                    cnt[v] += 1; by_char[(kind, v)] += 1
                    if v == "wrong_join": wrong.append((k, f"{m.group(1)}{ch}|{m.group(3)}", left + right, f"{left}-{right}"))
decided = cnt["correct_join"] + cnt["wrong_join"]
out = {"articles_with_xml_text": sum(1 for k in keys if gt.get(k)), "joins_total": sum(cnt.values()), **cnt,
       "wrong_join_share_of_decided": round(cnt["wrong_join"] / decided, 4) if decided else None,
       "by_hyphen_kind": {f"{a}:{b}": n for (a, b), n in sorted(by_char.items())}}
json.dump(out, open(os.path.join(ROOT, "results", "stage2", "dehyph_audit.json"), "w"), indent=1)
random.Random(3).shuffle(wrong)
with open(os.path.join(ROOT, "results", "stage2", "dehyph_wrong_joins_sample.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["key", "pdf_line_end", "dehyphenated_to", "xml_has"])
    w.writerows(wrong[:60])
print(json.dumps(out, indent=1)); print(Counter(x[3] for x in wrong).most_common(25))
