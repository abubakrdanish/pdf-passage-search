"""Extract text per page with PyMuPDF, chunk into passages, and parse the
publisher's JATS XML into ground-truth text units.

Extraction: PyMuPDF page.get_text("blocks"), default flags, content-stream
order (sort=False). This is what common RAG loaders do out of the box.
No cleanup beyond collapsing whitespace: no ligature normalisation, no
de-hyphenation, no OCR. The point is to measure the default.

Chunking (passages):
  * chunks never cross a page boundary, so every chunk has one page number
  * consecutive PyMuPDF text blocks on a page are packed greedily until the
    chunk reaches >= 120 words; a chunk is closed before it would exceed 300
  * a single block longer than 300 words is split into 250-word pieces
  * a trailing fragment < 40 words is merged into the previous chunk on the page

Outputs (all gitignored, under data/):
  pages.jsonl     one line per PDF page: key, page, chars (non-whitespace), n_words
  passages.jsonl  one line per passage: id, key, pmcid, title, page, chunk, text
  gt_units.jsonl  one line per article: XML text units with type
                  (paragraph | caption | table_row)
"""
import glob, json, os, re, sys, xml.etree.ElementTree as ET
from multiprocessing import Pool
import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
MIN_W, MAX_W, SPLIT_W, TAIL_W = 120, 300, 250, 40
WS = re.compile(r"\s+")

meta = {}
for line in open(os.path.join(DATA, "manifest.jsonl")):
    m = json.loads(line)
    if m.get("status") == "ok":
        meta[m["key"]] = m


def chunk_page(blocks):
    chunks, cur = [], []
    def flush():
        if cur: chunks.append(" ".join(cur))
        cur.clear()
    for b in blocks:
        words = b.split()
        if not words: continue
        if len(words) > MAX_W:
            flush()
            for i in range(0, len(words), SPLIT_W):
                chunks.append(" ".join(words[i:i + SPLIT_W]))
            continue
        if cur and len(" ".join(cur).split()) + len(words) > MAX_W:
            flush()
        cur.append(" ".join(words))
        if len(" ".join(cur).split()) >= MIN_W:
            flush()
    if cur:
        if chunks and len(" ".join(cur).split()) < TAIL_W:
            chunks[-1] = chunks[-1] + " " + " ".join(cur); cur.clear()
        else:
            flush()
    return chunks


# Ground-truth text from JATS. Elements whose XML text does not match what the
# PDF prints are replaced by a sentinel; 04_eval rejects any phrase window that
# contains it. That covers all cross-references (the XML expands [34-45] into
# 34,35,...,45, and may write "Table 1 and Table 2" for a printed "Tables 1 and 2"), formulas (TeX/MathML source vs rendered glyphs) and alt-text
# (not printed at all). Block elements get a space at their boundaries, so
# table cells and caption titles do not run together.
SENTINEL = "§"
BLOCK = {"p", "title", "label", "td", "th", "tr", "list-item", "caption", "break", "sec",
         "def", "term", "def-item", "attrib", "table", "thead", "tbody"}
DROP = {"alt-text", "long-desc", "object-id",
        # tables/figures nested inside a <p> are their own units, not paragraph text
        "table-wrap", "table-wrap-group", "fig", "fig-group"}

def local(tag): return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""

def is_sentinel(e):
    t = local(e.tag)
    return t in ("inline-formula", "disp-formula", "tex-math", "math") or \
        t == "xref"  # citations, and "Table 1"/"Fig. 2" refs the XML may word differently

def itertext(el):
    parts = [el.text or ""]
    def rec(e):
        t = local(e.tag)
        if t in DROP:
            pass
        elif is_sentinel(e):
            parts.append(f" {SENTINEL} ")
        else:
            parts.append(e.text or "")
            for c in e: rec(c)
            if t in BLOCK: parts.append(" ")
        parts.append(e.tail or "")
    for c in el: rec(c)
    return WS.sub(" ", "".join(parts)).strip()


def gt_units(xml_path):
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return []
    units = []
    parent = {c: p for p in root.iter() for c in p}
    def inside(el, tags):
        while el in parent:
            el = parent[el]
            if local(el.tag) in tags: return True
        return False
    # Main article only: never <sub-article>/<response> (peer review reports,
    # decision letters), which are in the XML but not in the PDF.
    front_back = [x for x in root.findall("./front/article-meta/abstract")
                  if x.get("abstract-type") not in ("graphical", "teaser", "toc", "web-summary")]
    front_back += root.findall("./body")
    for sec in front_back:
        for el in sec.iter():
            if inside(el, {"alt-text", "long-desc", "sub-article", "response", "supplementary-material"}): continue
            if el.tag == "p" and not inside(el, ("table-wrap", "fig", "caption", "table", "disp-formula", "p")):
                t = itertext(el)
                if t: units.append({"type": "paragraph", "text": t})
            elif el.tag == "caption":
                t = itertext(el)
                if t: units.append({"type": "caption", "text": t})
            elif el.tag == "tr":
                t = " ".join(itertext(c) for c in el if c.tag in ("td", "th"))
                if t.strip(): units.append({"type": "table_row", "text": t})
    return units


def process(key):
    d = os.path.join(DATA, "raw", key)
    pdf, xml = os.path.join(d, key + ".pdf"), os.path.join(d, key + ".xml")
    m = meta[key]
    pages, passages, err = [], [], None
    try:
        doc = pymupdf.open(pdf)
        for pno, page in enumerate(doc, start=1):
            blocks = [b[4] for b in page.get_text("blocks") if b[6] == 0]  # text blocks only
            text = "\n".join(blocks)
            pages.append({"key": key, "page": pno, "chars": len(WS.sub("", text)),
                          "n_words": len(text.split())})
            for ci, ch in enumerate(chunk_page(blocks)):
                passages.append({"id": f"{key}_p{pno}_c{ci}", "key": key, "pmcid": m["pmcid"],
                                 "title": m.get("title") or "", "page": pno, "chunk": ci, "text": ch})
        doc.close()
    except Exception as e:  # unreadable/corrupt PDF: recorded, not hidden
        err = f"{type(e).__name__}: {e}"
    return key, pages, passages, {"key": key, "units": gt_units(xml)}, err


if __name__ == "__main__":
    keys = sorted(meta)
    os.makedirs(os.path.join(DATA, "build"), exist_ok=True)
    outs = {n: open(os.path.join(DATA, "build", n + ".jsonl"), "w") for n in ("pages", "passages", "gt_units")}
    errs = []
    with Pool(max(1, os.cpu_count() - 2)) as pool:
        for i, (key, pages, passages, gt, err) in enumerate(pool.imap(process, keys, chunksize=4), 1):
            for p in pages: outs["pages"].write(json.dumps(p) + "\n")
            for p in passages: outs["passages"].write(json.dumps(p, ensure_ascii=False) + "\n")
            outs["gt_units"].write(json.dumps(gt, ensure_ascii=False) + "\n")
            if err: errs.append({"key": key, "error": err})
            if i % 250 == 0: print(f"  extracted {i}/{len(keys)}", flush=True)
    json.dump(errs, open(os.path.join(DATA, "build", "extract_errors.json"), "w"), indent=1)
    print(f"extracted {len(keys)} PDFs, {len(errs)} errors")
