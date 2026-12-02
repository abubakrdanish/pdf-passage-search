"""Build the small, separate `pmc_titles` index used for title autocomplete.

The main `pmc_passages` index is never modified. This index holds one document
per article (1,924) with a `completion` field.

Why a completion suggester for titles:
  * it is an in-memory FST, the fastest prefix lookup OpenSearch has, and the
    title set is tiny, so the memory cost is negligible;
  * it supports fuzzy prefixes ("nuro" -> "neuro...") natively;
  * it only matches from the start of an input, so each title is indexed with
    one input per word offset ("Detection of tau...", "of tau...", "tau...").
    A prefix can then start at any word. Inputs that start earlier in the
    title get a higher weight, so start-of-title matches rank first.

Reads data/manifest.jsonl (titles) only.
"""
import json, os, re, sys
from opensearchpy import OpenSearch, helpers

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
INDEX = "pmc_titles"
STOP = {"a", "an", "and", "the", "of", "in", "on", "for", "to", "with", "by", "at", "from", "or", "as", "is", "its"}
os_ = OpenSearch("http://localhost:9200", timeout=120)

if os_.indices.exists(index=INDEX):
    sys.exit(f"index '{INDEX}' already exists; refusing to overwrite. "
             f"Delete it yourself (curl -XDELETE localhost:9200/{INDEX}) if you mean to rebuild.")

os_.indices.create(index=INDEX, body={
    "settings": {"number_of_shards": 1, "number_of_replicas": 0},
    "mappings": {"properties": {
        "key": {"type": "keyword"}, "pmcid": {"type": "keyword"},
        "title": {"type": "keyword", "index": False},
        "suggest": {"type": "completion", "analyzer": "standard",
                    "preserve_separators": True, "preserve_position_increments": True,
                    "max_input_length": 100},
    }},
})

def inputs(title):
    words = title.split()
    out = []
    for i, w in enumerate(words):
        if i > 0 and re.sub(r"\W", "", w.lower()) in STOP:
            continue  # nobody starts typing a title fragment with "of"
        out.append({"input": [" ".join(words[i:])[:100]], "weight": max(1, 100 - i)})
    return out

def actions():
    for line in open(os.path.join(DATA, "manifest.jsonl")):
        m = json.loads(line)
        if m.get("status") != "ok": continue
        title = (m.get("title") or "").strip()
        if not title: continue
        yield {"_index": INDEX, "_id": m["key"],
               "_source": {"key": m["key"], "pmcid": m["pmcid"], "title": title, "suggest": inputs(title)}}

ok, errs = helpers.bulk(os_, actions(), raise_on_error=False)
os_.indices.refresh(index=INDEX)
os_.indices.forcemerge(index=INDEX, max_num_segments=1)
st = os_.indices.stats(index=INDEX)["indices"][INDEX]["primaries"]
print(json.dumps({"index": INDEX, "docs": st["docs"]["count"], "errors": len(errs) if isinstance(errs, list) else errs,
                  "size_bytes": st["store"]["size_in_bytes"]}))
