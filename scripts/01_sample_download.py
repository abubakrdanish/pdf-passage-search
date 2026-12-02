"""Uniform random sample of the PMC Open Access Subset, then polite cached download.

Source: PMC Cloud Service (s3://pmc-oa-opendata), read anonymously over HTTPS.
No account, no keys, no cost (AWS Open Data Sponsorship). See docs/legal.md.

1. Read every key in the daily S3 inventory (~8M article versions).
2. Bernoulli-sample lines with a fixed seed, shuffle.
3. For each candidate fetch its small JSON metadata; keep it if
   is_pmc_openaccess and pdf_url is present (one version per PMCID).
4. Download PDF + JATS XML into data/raw/<PMCID.v>/ . Never re-download.
   Stop at --target PDFs or --max-bytes, whichever first.
"""
import argparse, csv, gzip, glob, json, os, random, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
import requests

BASE = "https://pmc-oa-opendata.s3.amazonaws.com/"
UA = "pdf-passage-search-research/0.1 (one-off academic measurement)"

ap = argparse.ArgumentParser()
ap.add_argument("--target", type=int, default=2500)
ap.add_argument("--max-bytes", type=float, default=4.8e9)
ap.add_argument("--max-pdf-mb", type=float, default=40)
ap.add_argument("--seed", type=int, default=20261202)
ap.add_argument("--workers", type=int, default=4)
ap.add_argument("--out", default="data")
ap.add_argument("--inventory-date", default="2026-12-01T01-00Z")
a = ap.parse_args()

raw = os.path.join(a.out, "raw"); os.makedirs(raw, exist_ok=True)
manifest_path = os.path.join(a.out, "manifest.jsonl")
cand_path = os.path.join(a.out, "candidates.txt")

S = threading.local()
def sess():
    if not hasattr(S, "s"):
        S.s = requests.Session(); S.s.headers["User-Agent"] = UA
    return S.s

def get(url, stream=False):
    for attempt in range(4):
        try:
            r = sess().get(url, timeout=60, stream=stream)
            if r.status_code == 200: return r
            if r.status_code in (403, 404): return r
        except requests.RequestException:
            pass
        time.sleep(2 ** attempt)
    return None

# ---- 1-2. candidate list (cached) -------------------------------------
# The committed results/candidates.txt pins the sample. Inventory snapshots
# expire after 30 days, so the list is only rebuilt from the inventory if
# that file is missing.
COMMITTED = "results/candidates.txt"
if not os.path.exists(cand_path) and os.path.exists(COMMITTED):
    open(cand_path, "w").write(open(COMMITTED).read())
if not os.path.exists(cand_path):
    inv = os.path.join(a.out, "inventory"); os.makedirs(inv, exist_ok=True)
    if not glob.glob(os.path.join(inv, "*.csv.gz")):
        mpath = f"inventory-reports/pmc-oa-opendata/metadata/{a.inventory_date}/manifest.json"
        r = get(BASE + mpath)
        if r is None or r.status_code != 200:
            sys.exit(f"inventory {a.inventory_date} not available (snapshots expire after 30 days); "
                     f"pass --inventory-date with a current one")
        for f in r.json()["files"]:
            dest = os.path.join(inv, os.path.basename(f["key"]))
            if not os.path.exists(dest):
                with open(dest, "wb") as fh: fh.write(get(BASE + f["key"]).content)
            time.sleep(0.5)
    rng = random.Random(a.seed)
    p = 20000 / 8.0e6
    cands = []
    for f in sorted(glob.glob(os.path.join(a.out, "inventory", "*.csv.gz"))):
        with gzip.open(f, "rt") as fh:
            for row in csv.reader(fh):
                if rng.random() < p and row[1].startswith("metadata/PMC"):
                    cands.append(row[1][len("metadata/"):-len(".json")])
    rng.shuffle(cands)
    open(cand_path, "w").write("\n".join(cands) + "\n")
cands = open(cand_path).read().split()
print(f"candidates: {len(cands)}", flush=True)

# ---- resume state -------------------------------------------------------
seen, done, total_bytes = set(), {}, 0
if os.path.exists(manifest_path):
    for line in open(manifest_path):
        m = json.loads(line); seen.add(m["key"])
        if m.get("status") == "ok":
            done[m["pmcid"]] = m; total_bytes += m["pdf_bytes"] + m["xml_bytes"]
lock = threading.Lock()
mf = open(manifest_path, "a")

def record(m):
    with lock:
        mf.write(json.dumps(m) + "\n"); mf.flush()

def fetch_file(url_s3, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return os.path.getsize(dest)
    url = BASE + url_s3.split("s3://pmc-oa-opendata/", 1)[1].split("?", 1)[0]
    r = get(url, stream=True)
    if r is None or r.status_code != 200: return -1
    tmp = dest + ".part"; n = 0
    with open(tmp, "wb") as fh:
        for chunk in r.iter_content(1 << 16):
            fh.write(chunk); n += len(chunk)
            if n > a.max_pdf_mb * 1e6: break
    if n > a.max_pdf_mb * 1e6:
        os.remove(tmp); return -2
    os.rename(tmp, dest); return n

stop = threading.Event()
def work(key):
    global total_bytes
    if stop.is_set() or key in seen: return
    time.sleep(0.1)  # politeness: ~<=40 req/s across 4 workers, usually far less
    r = get(BASE + "metadata/" + key + ".json")
    if r is None or r.status_code != 200:
        record({"key": key, "status": "meta_fail"}); return
    j = r.json()
    pmcid = j.get("pmcid")
    if not j.get("is_pmc_openaccess"):
        record({"key": key, "status": "not_oa"}); return
    if not j.get("pdf_url"):
        record({"key": key, "status": "no_pdf"}); return
    with lock:
        if pmcid in done or stop.is_set(): return
        done[pmcid] = None  # reserve
    d = os.path.join(raw, key); os.makedirs(d, exist_ok=True)
    pb = fetch_file(j["pdf_url"], os.path.join(d, key + ".pdf"))
    xb = fetch_file(j["xml_url"], os.path.join(d, key + ".xml")) if pb > 0 else -1
    if pb <= 0 or xb <= 0:
        with lock: done.pop(pmcid, None)
        record({"key": key, "pmcid": pmcid, "status": "too_big" if pb == -2 else "dl_fail"}); return
    m = {"key": key, "pmcid": pmcid, "status": "ok", "title": j.get("title"),
         "citation": j.get("citation"), "license": j.get("license_code"),
         "is_historical_ocr": j.get("is_historical_ocr"), "is_manuscript": j.get("is_manuscript"),
         "pdf_bytes": pb, "xml_bytes": xb}
    with lock:
        done[pmcid] = m; total_bytes += pb + xb
        n_ok = sum(1 for v in done.values() if v)
        if n_ok >= a.target or total_bytes >= a.max_bytes: stop.set()
    record(m)
    if n_ok % 100 == 0:
        print(f"  {n_ok} PDFs, {total_bytes/1e9:.2f} GB", flush=True)

t0 = time.time()
with ThreadPoolExecutor(a.workers) as ex:
    list(ex.map(work, cands))
n_ok = sum(1 for v in done.values() if v)
print(f"done: {n_ok} PDFs, {total_bytes/1e9:.2f} GB, {time.time()-t0:.0f}s")
