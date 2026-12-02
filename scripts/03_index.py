"""Create the passage index and bulk-load passages.jsonl. BM25 only, no vectors.

Mapping: `text` uses the standard analyzer (Unicode word segmentation +
lowercase, no stemming, no stopwords, no ASCII/NFKC folding), indexed with
offsets so the unified highlighter can return the exact matched span.
BM25 parameters are OpenSearch defaults (k1=1.2, b=0.75).
"""
import json, os, sys, time
from opensearchpy import OpenSearch, helpers

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
INDEX = os.environ.get("PPS_INDEX", "pmc_passages")
os_ = OpenSearch("http://localhost:9200", timeout=120)

if os_.indices.exists(index=INDEX):
    sys.exit(f"index '{INDEX}' already exists; refusing to overwrite. "
             f"Delete it yourself (curl -XDELETE localhost:9200/<index>) if you mean to rebuild.")

os_.indices.create(index=INDEX, body={
    "settings": {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "-1"},
    "mappings": {"properties": {
        "key":   {"type": "keyword"},
        "pmcid": {"type": "keyword"},
        "title": {"type": "text", "fields": {"raw": {"type": "keyword", "ignore_above": 512}}},
        "page":  {"type": "integer"},
        "chunk": {"type": "integer"},
        "text":  {"type": "text", "analyzer": "standard", "index_options": "offsets"},
    }},
})

def actions():
    for line in open(os.path.join(DATA, "build", "passages.jsonl")):
        p = json.loads(line)
        yield {"_index": INDEX, "_id": p.pop("id"), "_source": p}

t0 = time.time()
ok, errors = helpers.bulk(os_, actions(), chunk_size=2000, request_timeout=300, raise_on_error=False)
os_.indices.put_settings(index=INDEX, body={"refresh_interval": "1s"})
os_.indices.refresh(index=INDEX)
os_.indices.forcemerge(index=INDEX, max_num_segments=1, request_timeout=600)
dt = time.time() - t0
stats = os_.indices.stats(index=INDEX)["indices"][INDEX]["primaries"]
out = {"passages_indexed": stats["docs"]["count"], "bulk_errors": len(errors) if isinstance(errors, list) else errors,
       "index_size_bytes": stats["store"]["size_in_bytes"], "index_seconds": round(dt, 1)}
print(json.dumps(out))
json.dump(out, open(os.path.join(DATA, "build", "index_stats.json"), "w"))
