"""Stage 2: extract every PDF with one configuration and chunk it with stage 1's
unchanged chunker. Output (gitignored): data/stage2/<config>/{pages,passages}.jsonl,
timing.json, errors.json.

  python -I scripts/stage2/extract.py <config> [--keys FILE] [--workers N] [--tag NAME]

Configurations (see PREREGISTRATION_STAGE2.md):
  pymupdf_default      get_text("blocks"), default flags (= stage 1)
  pymupdf_dehyph       + de-hyphenation (*)
  pymupdf_fold         ligatures expanded (no TEXT_PRESERVE_LIGATURES) + NFKC
  pymupdf_dehyph_fold  both
  pymupdf_sort         get_text("blocks", sort=True)
  pdfplumber           page.extract_text(), defaults; lines are the blocks
  pdfminer             extract_pages(), default LAParams; LTTextContainer text
  docling              DocumentConverter, do_ocr=False, table structure on;
                       document items are the blocks (tables: one row per block)

(*) PyMuPDF 2.2 silently ignores TEXT_DEHYPHENATE in "blocks" mode (it is
honoured only in "text" mode). De-hyphenation is therefore applied per block
with MuPDF's own rule, verified identical (ignoring whitespace) to
get_text("text", flags=TEXTFLAGS_TEXT | TEXT_DEHYPHENATE) on 2,155 of 2,155
pages in three random 60-article samples: a line ending in -, U+00AD, U+2010
or U+2011 is joined to the next line of the same block; a hyphen ending a
block's last line is deleted without joining.
"""
import argparse, importlib.util, json, os, re, sys, time, unicodedata
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_argv = sys.argv; sys.argv = [_argv[0], "data"]          # 02_extract reads argv[1] at import
spec = importlib.util.spec_from_file_location("extract1", os.path.join(ROOT, "scripts", "02_extract.py"))
E1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(E1)
sys.argv = _argv
chunk_page = E1.chunk_page              # stage 1 chunker, unchanged
WS = re.compile(r"\s+")
JOIN = re.compile(r"[-­‐‑]\n(?=.)", re.S)
TAIL = re.compile(r"[-­‐‑]\n$")
def dehyph_block(b): return TAIL.sub("\n", JOIN.sub("", b))

def pdf_path(key): return os.path.join(ROOT, "data", "raw", key, key + ".pdf")

# --- per-library page extractors: return [(page_no, [block_text, ...]), ...]
def ex_pymupdf(key, cfg):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False); pymupdf.TOOLS.mupdf_display_warnings(False)
    flags = pymupdf.TEXTFLAGS_BLOCKS
    if "fold" in cfg: flags &= ~pymupdf.TEXT_PRESERVE_LIGATURES
    out = []
    with pymupdf.open(pdf_path(key)) as doc:
        for pno, page in enumerate(doc, start=1):
            if cfg == "pymupdf_default":
                blocks = [b[4] for b in page.get_text("blocks") if b[6] == 0]
            else:
                blocks = [b[4] for b in page.get_text("blocks", flags=flags, sort=(cfg == "pymupdf_sort")) if b[6] == 0]
            if "dehyph" in cfg: blocks = [dehyph_block(b) for b in blocks]
            if "fold" in cfg: blocks = [unicodedata.normalize("NFKC", b) for b in blocks]
            out.append((pno, blocks))
    return out

def ex_pdfplumber(key, cfg):
    import pdfplumber, logging
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    out = []
    with pdfplumber.open(pdf_path(key)) as doc:
        for pno, page in enumerate(doc.pages, start=1):
            t = page.extract_text() or ""
            out.append((pno, [l for l in t.split("\n") if l.strip()]))
            page.flush_cache()
    return out

def ex_pdfminer(key, cfg):
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer, LAParams
    import logging; logging.getLogger("pdfminer").setLevel(logging.ERROR)
    return [(pno, [el.get_text() for el in layout if isinstance(el, LTTextContainer)])
            for pno, layout in enumerate(extract_pages(pdf_path(key), laparams=LAParams()), start=1)]

_DOCLING = None
def ex_docling(key, cfg):
    global _DOCLING
    if _DOCLING is None:
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.datamodel.base_models import InputFormat
        po = PdfPipelineOptions(); po.do_ocr = False; po.do_table_structure = True
        _DOCLING = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=po)})
    from docling_core.types.doc import TableItem
    doc = _DOCLING.convert(pdf_path(key)).document
    pages = {p: [] for p in sorted(doc.pages)}
    for item, _lvl in doc.iterate_items():
        if not getattr(item, "prov", None): continue
        pno = item.prov[0].page_no
        if isinstance(item, TableItem):
            rows = {}
            for c in item.data.table_cells:
                rows.setdefault(c.start_row_offset_idx, []).append((c.start_col_offset_idx, c.text))
            for r in sorted(rows): pages.setdefault(pno, []).append(" ".join(t for _, t in sorted(rows[r]) if t))
        elif getattr(item, "text", None):
            pages.setdefault(pno, []).append(item.text)
    return sorted(pages.items())

EXTRACT = {"pymupdf_default": ex_pymupdf, "pymupdf_dehyph": ex_pymupdf, "pymupdf_fold": ex_pymupdf,
           "pymupdf_dehyph_fold": ex_pymupdf, "pymupdf_sort": ex_pymupdf,
           "pdfplumber": ex_pdfplumber, "pdfminer": ex_pdfminer, "docling": ex_docling}

META = {}
for _line in open(os.path.join(ROOT, "data", "manifest.jsonl")):   # module level: spawned workers need it
    _m = json.loads(_line)
    if _m.get("status") == "ok": META[_m["key"]] = _m

def process(args):
    key, cfg = args
    m = META[key]; t0 = time.perf_counter(); pages, passages, err = [], [], None
    try:
        for pno, blocks in EXTRACT[cfg](key, cfg):
            text = "\n".join(blocks)
            pages.append({"key": key, "page": pno, "chars": len(WS.sub("", text)), "n_words": len(text.split())})
            for ci, ch in enumerate(chunk_page(blocks)):
                passages.append({"id": f"{key}_p{pno}_c{ci}", "key": key, "pmcid": m["pmcid"],
                                 "title": m.get("title") or "", "page": pno, "chunk": ci, "text": ch})
    except Exception as e:
        err = f"{type(e).__name__}: {str(e)[:200]}"
    return key, pages, passages, err, time.perf_counter() - t0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config", choices=sorted(EXTRACT)); ap.add_argument("--keys")
    ap.add_argument("--workers", type=int, default=8); ap.add_argument("--tag")
    a = ap.parse_args()
    keys = sorted(META) if not a.keys else sorted(open(a.keys).read().split())
    out = os.path.join(ROOT, "data", "stage2", a.tag or a.config); os.makedirs(out, exist_ok=True)
    fp, fs = open(os.path.join(out, "pages.jsonl"), "w"), open(os.path.join(out, "passages.jsonl"), "w")
    errs, per_doc = [], {}
    t0 = time.time()
    if a.workers > 1:
        pool = Pool(a.workers); it = pool.imap(process, [(k, a.config) for k in keys], chunksize=2)
    else:
        pool = None; it = map(process, [(k, a.config) for k in keys])
    for i, (key, pages, passages, err, dt) in enumerate(it, 1):
        for p in pages: fp.write(json.dumps(p) + "\n")
        for p in passages: fs.write(json.dumps(p, ensure_ascii=False) + "\n")
        if err: errs.append({"key": key, "error": err})
        per_doc[key] = round(dt, 3)
        if i % 250 == 0 or (a.config == "docling" and i % 25 == 0):
            print(f"  {a.config}: {i}/{len(keys)} {time.time() - t0:.0f}s", flush=True)
    if pool: pool.close(); pool.join()
    fp.close(); fs.close()
    wall = time.time() - t0
    json.dump(errs, open(os.path.join(out, "errors.json"), "w"), indent=1)
    json.dump({"config": a.config, "articles": len(keys), "workers": a.workers, "wall_seconds": round(wall, 1),
               "sum_per_article_seconds": round(sum(per_doc.values()), 1), "errors": len(errs),
               "hardware": "Apple M4 (10 cores), 24 GB RAM"}, open(os.path.join(out, "timing.json"), "w"), indent=1)
    print(f"{a.config}: {len(keys)} articles, {wall:.0f}s wall, {len(errs)} errors")
