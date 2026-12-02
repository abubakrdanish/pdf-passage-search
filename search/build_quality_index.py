"""Build `pmc_passages_q`: a copy of the passage index with an extraction-quality
weight on every passage, for function_score ranking.

The published `pmc_passages` index is not touched. This copy uses the identical
mapping (read from pmc_passages) plus three fields, and is loaded from the same
data/build/passages.jsonl with the same ids, so its BM25 scores are identical.

Added fields (per passage):
  page_chars      non-whitespace characters extracted from the passage's page
  recognisable    the article's recognisable-word share (results/articles.csv)
  quality_weight  0.9 + 0.1 * q, where
                    q = min(1, page_chars / 500) * min(1, recognisable / 0.9)
                  so the weight lies in [0.90, 1.00]. A clean page (>= 500
                  chars, >= 90% recognisable words) gets 1.00; the worst page
                  gets 0.90. Ranking multiplies BM25 by this weight: enough to
                  break near-ties, not enough to bury a poor page that matches.
                  500 chars is the README's "sparse page" line; 0.9 is just
                  below the corpus median recognisable share (0.95).
"""
import csv, json, os, sys
from opensearchpy import OpenSearch, helpers

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
SRC, DST = "pmc_passages", "pmc_passages_q"
PAGE_FULL, RECOG_FULL, FLOOR = 500, 0.9, 0.9
os_ = OpenSearch("http://localhost:9200", timeout=300)

if os_.indices.exists(index=DST):
    sys.exit(f"index '{DST}' already exists; refusing to overwrite. "
             f"Delete it yourself (curl -XDELETE localhost:9200/{DST}) if you mean to rebuild.")

mapping = os_.indices.get_mapping(index=SRC)[SRC]["mappings"]
mapping["properties"].update({"page_chars": {"type": "integer"}, "recognisable": {"type": "float"},
                              "quality_weight": {"type": "float"}})
os_.indices.create(index=DST, body={"settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1"},
                                    "mappings": mapping})

page_chars = {}
for line in open(os.path.join(DATA, "build", "pages.jsonl")):
    p = json.loads(line); page_chars[(p["key"], p["page"])] = p["chars"]
recog = {r["key"]: float(r["recognisable_word_share"]) for r in csv.DictReader(open("results/articles.csv"))}

def weight(chars, rec):
    q = min(1.0, chars / PAGE_FULL) * min(1.0, rec / RECOG_FULL)
    return round(FLOOR + (1 - FLOOR) * q, 4)

stats = {"lt_1": 0, "min": 1.0}
def actions():
    for line in open(os.path.join(DATA, "build", "passages.jsonl")):
        p = json.loads(line); pid = p.pop("id")
        c = page_chars.get((p["key"], p["page"]), 0); r = recog.get(p["key"], 1.0)
        w = weight(c, r)
        stats["lt_1"] += w < 1; stats["min"] = min(stats["min"], w)
        yield {"_index": DST, "_id": pid, "_source": {**p, "page_chars": c, "recognisable": r, "quality_weight": w}}

ok, errs = helpers.bulk(os_, actions(), chunk_size=2000, request_timeout=300, raise_on_error=False)
os_.indices.put_settings(index=DST, body={"refresh_interval": "1s"})
os_.indices.refresh(index=DST)
os_.indices.forcemerge(index=DST, max_num_segments=1, request_timeout=600)
st = os_.indices.stats(index=DST)["indices"][DST]["primaries"]
print(json.dumps({"index": DST, "docs": st["docs"]["count"], "errors": len(errs) if isinstance(errs, list) else errs,
                  "size_bytes": st["store"]["size_in_bytes"], "passages_weight_below_1": stats["lt_1"],
                  "min_weight": stats["min"]}))
