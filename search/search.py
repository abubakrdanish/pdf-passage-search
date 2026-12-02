"""Passage search: CLI and tiny local web page over the same query.

  python search/search.py "your query"          # CLI
  python search/search.py --serve [--port 8765]  # http://127.0.0.1:8765

Returns passages with OpenSearch's own highlighting (unified highlighter,
HTML-encoded so passage text can never inject markup), plus title, PMCID
and page number.
"""
import argparse, html, json, os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from opensearchpy import OpenSearch

INDEX = os.environ.get("PPS_INDEX", "pmc_passages")
os_ = OpenSearch("http://localhost:9200", timeout=30)
HERE = os.path.dirname(os.path.abspath(__file__))


def search(q, k=10):
    body = {"size": k, "_source": ["key", "pmcid", "title", "page", "chunk"],
            "query": {"match": {"text": q}},
            "highlight": {"encoder": "html", "pre_tags": ["<mark>"], "post_tags": ["</mark>"],
                          "fields": {"text": {"number_of_fragments": 0}}}}
    r = os_.search(index=INDEX, body=body)
    out = []
    for h in r["hits"]["hits"]:
        s = h["_source"]
        out.append({"id": h["_id"], "score": round(h["_score"], 2), "title": s["title"], "pmcid": s["pmcid"],
                    "page": s["page"], "passage_html": h.get("highlight", {}).get("text", [""])[0]})
    return {"total": r["hits"]["total"]["value"], "total_is_lower_bound": r["hits"]["total"]["relation"] == "gte", "took_ms": r["took"], "hits": out}


def cli(q):
    res = search(q)
    print(f"{res['total']}{'+' if res['total_is_lower_bound'] else ''} matching passages, {res['took_ms']} ms\n")
    for i, h in enumerate(res["hits"], 1):
        txt = html.unescape(re.sub(r"<mark>(.*?)</mark>", "\033[1;33m\\1\033[0m", h["passage_html"]))
        print(f"[{i}] {h['title']}\n    {h['pmcid']}  page {h['page']}  score {h['score']}\n    {txt}\n")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, ctype, data):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/search":
            q = parse_qs(u.query).get("q", [""])[0][:500]
            self.send(200, "application/json", json.dumps(search(q) if q.strip() else {"hits": []}).encode())
        elif u.path in ("/", "/index.html"):
            self.send(200, "text/html; charset=utf-8", open(os.path.join(HERE, "index.html"), "rb").read())
        else:
            self.send(404, "text/plain", b"not found")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="*"); ap.add_argument("--serve", action="store_true")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    if a.serve:
        print(f"http://127.0.0.1:{a.port}"); ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
    elif a.query:
        cli(" ".join(a.query))
    else:
        ap.print_help()
