# Can you find what's in your PDFs?

**990 of 1,000 ten-word quotes from publishers' XML were found in the top 10 (Recall@10 0.990, Recall@1 0.951, MRR 0.967), searching 86,308 BM25 passages from 1,924 PubMed Central PDFs.**
**But 213 of those 1,000 quotes (21.3%) did not survive PDF text extraction intact.** Most were line-end hyphenation (114) and ligatures (44); some glyph errors change meaning (`μg/ml` became `mg/ml`). BM25 papered over almost all of it: after manual review, **0 of the 10 misses were ranking failures**. 7 were extraction failures and 3 were text the PDF doesn't contain.
**8 of 1,924 articles (0.4%) are effectively unsearchable** (7 image-only scans, 1 broken encoding). A further 89 (4.6%), mostly 19th- and early-20th-century scans, have no independent ground truth, so their text quality is only estimated.

![Failure categories](results/failure_categories.png)

---

## The question

Every RAG and PDF-search demo quietly assumes its PDFs extracted cleanly. This project measures that assumption instead. It indexes a few thousand real research PDFs at passage level with plain BM25. It then checks, mechanically, whether text known to be in a PDF can be found, and when it can't, why not.

There are no embeddings, no LLM and no reranking. The only model-free knobs are the extraction library, the chunker and the analyzer.

## Setup

| | |
|---|---|
| **Corpus** | 1,924 PDFs, a uniform random sample of the **PubMed Central Open Access Subset** (seed 20261202), 21,974 pages, 4.61 GB of PDFs |
| **Source** | PMC Cloud Service, anonymous HTTPS, no account or keys. Robots.txt and terms read and quoted in [docs/legal.md](docs/legal.md) |
| **Extraction** | **PyMuPDF 2.2 (MuPDF 1.28.6)**, `page.get_text("blocks")`, default flags, content-stream order. No OCR, no de-hyphenation, no ligature folding |
| **Chunking** | Never crosses a page, so every passage has exactly one page number. Text blocks are packed greedily to ≥120 words and closed before 300. Blocks over 300 words are split into 250-word pieces, and a page's trailing fragment under 40 words is merged into the previous chunk. Median 144 words (p10 76, p90 250, max 335). No overlap |
| **Index** | OpenSearch 3.1.0, one shard, `standard` analyzer (no stemming, no stopwords, no Unicode folding), BM25 defaults (k1 1.2, b 0.75), offsets stored for highlighting. 86,308 passages, 119 MB on disk |
| **Hardware** | Apple M4 (10 cores), 24 GB RAM, macOS. Docker 29.2 with 16 GB, OpenSearch heap 4 GB. Python 3.14 |
| **Build time** | download 839 s (network-bound), extract 23 s, index 9 s, evaluate 8 s, analyse 9 s ([results/timings.csv](results/timings.csv)) |

## Method: known-item retrieval, two ways

**Phrase rule (both evals, stated exactly).** Split the source text on whitespace. Consider every window of exactly **10 consecutive tokens**, in random order. Accept the first window in which **at least 5 tokens are purely alphabetic with at least 4 letters** after stripping surrounding punctuation. This is a content-word filter, so a phrase isn't mostly numbers or stopwords. **No corpus-frequency distinctiveness filter** is applied, so boilerplate phrases can be drawn. Query: `{"match": {"text": phrase}}`, an OR of terms ranked by BM25, top 100.

**Eval A: the spec as written.** 1,000 indexed passages are sampled at random, and a phrase is taken *from the indexed passage itself*. A hit is that exact passage id. This tests indexing, chunk integrity and ranking. It **cannot** detect extraction failures: garbled text still matches itself, and an image-only page produces no passage to sample.

**Eval B: independent ground truth (the one that answers the question).** 1,000 articles are sampled at random, and a phrase is taken from the **publisher's JATS XML** for that article, never from the PDF. It is then queried against the PDF-derived index. A hit is a passage from the same article containing at least 80% of the phrase's tokens. Units (paragraphs, captions, table rows) are drawn with probability proportional to their length; the draw gave 946 paragraphs, 39 captions and 15 table rows. Phrases never span a citation, formula, cross-reference or alt-text: the XML spells these differently from the printed page (it expands `[34–45]` into `34,35,…,45`, embeds TeX source, and so on), which would create false failures.

## Results

### Retrieval (1,000 queries each)

| | Recall@1 | Recall@10 | MRR@100 |
|---|---|---|---|
| **Eval B**: quote from publisher XML | **0.951** (95% CI 0.936–0.963) | **0.990** (0.982–0.995) | **0.967** |
| **Eval A**: quote from the indexed passage | **0.914** (0.895–0.930) | **0.984** (0.974–0.990) | **0.945** |
| Eval A, diagnostic, as an exact `match_phrase` query | 0.971 | 0.989 | |

Eval A scores *lower* than Eval B because their hit definitions differ. A needs the exact passage, so a neighbouring passage of the same paper outranking it counts as a miss. B accepts any passage of the right article that contains the text. The phrase-query diagnostic finds 997 of 1,000 source passages in the top 100, and the 3 it doesn't are licence boilerplate shared by 195–228 passages. **No passage was lost by indexing.**

Of the 86 Eval A queries where the source passage wasn't ranked first:

- **37**: rank 2–10, outranked by another passage of the *same article*. BM25 prefers the passage that repeats the terms.
- **22**: outranked by a different article (16 at rank 2–10, 6 outside the top 10).
- **27**: duplicate text, where the exact phrase occurs in several passages (licence statements, author contributions). 10 of these fall outside the top 10.

### The finding: classify every failure (Eval B)

Each Eval B query is classified by deterministic rules (first match wins; full rules in [scripts/05_analyze.py](scripts/05_analyze.py)). The test is whether the phrase's token sequence is intact in one passage, and if not, what normalisation or condition makes it match.

| Category (automatic) | Quote not intact | …and not found in top 10 |
|---|---|---|
| Garbled: line-end hyphenation (`tran- scription`, soft hyphens) | 114 | 0 |
| Garbled: ligatures / Unicode (`ﬁ` U+FB01 kept as one glyph) | 44 | 3 |
| Reading order / column interleaving (a table or sidebar dropped mid-sentence) | 17 | 4 |
| Running headers, footers, line numbers injected mid-sentence | 11 | 0 |
| Garbled: glyph substituted or dropped (`μg`→`mg`, `NFκB`→`NFB`, `β`→`b`, `They`→`Tey`) | 10 | 0 |
| Garbled: spacing lost or added (`wheremalesandfemalesdemonstrated`) | 9 | 1 |
| Chunk boundary split the phrase | 5 | 0 |
| Table text flattened | 1 | 0 |
| No text layer (image-only scan) | 1 | 1 |
| Text not in the PDF's text layer | 1 | 1 |
| **Genuine retrieval failure** (text intact and indexed, BM25 ranked it below 10) | n/a (text intact) | **0** |
| **Total** | **213 of 1,000** | **10 of 1,000** |

**Manual check (observed).** I read all 10 misses beside the extracted text ([results/manual_review_misses.csv](results/manual_review_misses.csv)). 6 automatic labels were right. The 4 labelled "reading order" were really a symbol font extracting `±` as `6` and `−` as `2` (broken encoding), a running header injected mid-sentence, and **2 sentences that differ between the XML and the PDF** (different text versions, not a pipeline failure). Reviewed, the 10 misses are **7 extraction failures** (3 ligature, 1 encoding, 1 spacing, 1 injected header, 1 no text layer), **3 cases where the XML text isn't in the PDF**, and **0 ranking failures**.

In a random sample of 25 damaged-but-found cases, 20 of the original labels were right. 4 of the 5 wrong ones were "reading order" cases that were really glyph errors, so I added the glyph rule above. It now labels 23 of those 25 correctly, and all 10 cases it claims across the run were checked by eye. **Read "reading order" as an upper bound.** It is the least reliable rule, and genuine two-column interleaving is rarer than its count suggests.

### How much of the corpus is effectively unsearchable?

| Level | Count | Share |
|---|---|---|
| **Articles with no usable text** (image-only scans with no text layer, or a broken font encoding) | **8 of 1,924** | **0.42%** (95% CI 0.21–0.82%) |
| **Quoted content that cannot be found** because of extraction or chunking (born-digital articles, Eval B) | **7 of 1,000** reviewed (9 automatic) | **0.7%** (0.3–1.4%) |
| **Quotes that do not survive extraction verbatim**: wrong for exact-match, phrase search, highlighting, or citation checks that compare strings | **213 of 1,000** | **21.3%** (18.9–24.0%) |
| Articles with **no independent ground truth** (no body text in the XML), mostly historical scans | 89 of 1,924 | 4.6% |

All 7 no-text-layer articles are page images with no text layer. Six come from journals of 1872–1915 and one from 2000, and 5 of the 7 are not flagged as historical OCR in PMC's metadata.

For scanned articles there is no ground truth, so their quality is estimated only by a proxy. The **recognisable-word share** is the fraction of extracted words of 3 or more letters that appear anywhere in the corpus's XML. Articles with text below a threshold:

| Threshold | 0.5 | 0.7 | 0.8 | 0.85 |
|---|---|---|---|---|
| Articles | 1 | 5 | 15 | 27 |

The median is 0.94 for the 82 articles flagged as historical OCR and 0.95 for everything else, so PMC's OCR text layers are mostly usable.

### Characters extracted per page (21,974 pages)

![Characters per page](results/chars_per_page.png)

| p1 | p5 | p10 | p25 | median | p75 | p90 | p99 | mean |
|---|---|---|---|---|---|---|---|---|
| 209 | 815 | 1,304 | 2,260 | 3,413 | 4,591 | 5,754 | 8,202 | 3,507 |

The bad tail: **31 pages extract 0 characters, 56 pages extract fewer than 50, 210 fewer than 200 and 543 fewer than 500**. Not all of these are failures: figure-only pages and short final pages legitimately carry little text. Full histogram in [results/chars_per_page_hist.csv](results/chars_per_page_hist.csv).

## Interpretation

These are inferred from the counts above, not separately measured.

- **The pipeline works.** Nothing was lost in indexing, and BM25 finds 99% of 10-word quotes from born-digital papers. In this sample, no quote whose text was intact failed to rank.
- **The text it finds is not the text that was written.** About 1 in 5 quotes is altered by extraction, mostly by fixable defaults: un-joined hyphenation and preserved ligature glyphs. BM25 shrugs this off because 8 surviving words out of 10 are plenty. Anything that relies on **exact strings** does not: phrase queries, highlight spans, "is this quote really in the source?" checks in RAG, and dedup by text. The glyph errors are worse than cosmetic. `μg` read as `mg` and `µm` as `mm` silently change quantities by 1,000×.
- **Unsearchable PDFs are rare in this corpus but concentrated.** The no-text and low-quality cases are almost all scans from old journals. A corpus of legacy or scanned documents would look very different.
- **Chunk boundaries barely matter here** (5 of 1,000). Chunks follow PyMuPDF's text blocks, which line up with paragraphs, and a 10-word quote rarely spans a paragraph. Phrases that span a page break showed up as "running header injected" instead.

## Caveats (read these before quoting the numbers)

- **Known-item search is a much easier task than real search.** It tests whether the pipeline preserves and retrieves text. It does **not** test whether BM25 answers questions well, and a 0.99 Recall@10 here says nothing about relevance for real information needs.
- **One corpus, one domain, one extraction library, one analyzer.** These are biomedical, mostly publisher-typeset born-digital PDFs, extracted with **PyMuPDF 2.2 at default settings**. Another library (pdfminer, pypdf, GROBID, Docling, an OCR pass) would give different failure rates. A different analyzer (ICU folding fixes ligatures) or PyMuPDF's de-hyphenation flag would remove much of the 21.3%. I did not test either; see *Cut for time*.
- **Chunking choices affect the result.** Page-bounded, block-packed, 120–300-word chunks with no overlap. Overlapping chunks would remove the 5 chunk-boundary cases; longer chunks would change BM25 length normalisation.
- **Eval B describes born-digital articles only.** It needs the publisher's XML body text, which 89 articles (4.6%, mostly scans) lack. Only 3 historical-OCR articles entered Eval B. Scanned content is assessed only by the no-text check and the recognisable-word proxy.
- **The phrase rule hides some failures.** Windows spanning citations, formulas or cross-references are rejected, so superscript citations fused onto words (`diameters13`) and garbled equations are **not measured**. Table rows rarely contain 10 tokens with 5 content words, so table text is under-sampled (15 table-row phrases).
- **The classifier is rule-based.** Manual review covered all 10 misses and 25 sampled defects, not all 213. The glyph rule was added after seeing that sample, so its accuracy on that sample is not an independent test. "Reading order" over-counts.
- **Iteration, disclosed.** The first Eval B runs exposed bugs in *my* XML ground truth: peer-review sub-articles included, table cells concatenated without spaces, citations expanded, and then captions and tables accidentally dropped. Each fix changes the units, so the random draw changes. Earlier, buggier runs gave Recall@10 between 0.977 and 0.990. A file-ordering bug that changed Eval A's sample between runs was also fixed, and the build is now byte-for-byte deterministic. The numbers above are from the final code.
- **Sample.** Uniform over article versions in the 2026-12-01 bucket inventory, keeping OA-subset versions with a PDF, one per PMCID. 5 PDFs over 40 MB were skipped. Download stopped at the 4.8 GB cap, giving **1,924 PDFs**, just under the 2,000 target, to stay below a 5 GB limit.
- **Licences vary per article** (1,217 CC BY, 251 CC BY-NC-ND, 222 CC BY-NC, 98 with no licence code in the metadata, and others; listed per article in [results/articles.csv](results/articles.csv)). No PDFs or extracted text are redistributed here; the committed query phrases are 10-word excerpts.

## Cut for time

- No comparison of extraction libraries, de-hyphenation or ICU folding (the obvious follow-up: re-run this measurement per setting).
- No OCR pass on the 7 image-only articles.
- No ground truth for the 89 scanned articles beyond the proxy.
- Manual review limited to 35 cases.

## Reproduce

```bash
./run_all.sh
```

This creates a venv, starts OpenSearch in Docker, re-draws the same sample from the committed candidate list ([results/candidates.txt](results/candidates.txt)), downloads about 4.8 GB, then extracts, indexes, evaluates and writes everything in `results/`. The download takes about 15 minutes on a fast connection, and everything else about a minute. The sample is fixed by the candidate list; the exact set of the last few PDFs before the byte cap can differ slightly between runs because downloads are concurrent.

Then search:

```bash
.venv/bin/python search/search.py "tau propagation prion-like spread"   # CLI
.venv/bin/python search/search.py --serve                                # http://127.0.0.1:8765
```

> **Security note.** `docker-compose.yml` runs OpenSearch with the **security plugin disabled**, bound to `127.0.0.1` only. That's fine for a local experiment. **Do not copy it into anything reachable from a network.**

The indexer refuses to overwrite an existing `pmc_passages` index. Delete it yourself first if you mean to rebuild.

## Screenshots

Real searches over the real index:

- [docs/screenshots/search_1.png](docs/screenshots/search_1.png): a topical query.
- [docs/screenshots/search_2.png](docs/screenshots/search_2.png): a topical query.
- [docs/screenshots/search_3.png](docs/screenshots/search_3.png): a quote from a paper's XML. The top hit is right, but the publisher's "differences" is printed `differ- ences` and so isn't highlighted. That is the finding, in one picture.

## Files

| Path | What |
|---|---|
| `scripts/01_sample_download.py` | inventory → uniform sample → polite, cached download |
| `scripts/02_extract.py` | PyMuPDF per-page extraction, chunking, JATS ground-truth units |
| `scripts/03_index.py` | index mapping and bulk load |
| `scripts/04_eval.py` | Eval A and Eval B queries |
| `scripts/05_analyze.py` | metrics, failure classifier, charts |
| `search/` | CLI and local web page |
| `results/metrics.json` | every headline number, with counts and CIs |
| `results/eval_a.csv`, `results/eval_b.csv` | every query, phrase, rank and category |
| `results/manual_review_misses.csv` | automatic vs reviewed label for each Eval B miss |
| `results/articles.csv` | per-article pages, chars/page, recognisable-word share, licence |
| `docs/legal.md` | source decision, robots.txt and terms, verbatim |

## Next

Embeddings are the obvious next project, and they inherit every one of these extraction defects. Cheaper first steps: turn on de-hyphenation, add ICU folding, and re-run this exact measurement.

---

*Data: NIH NLM NCBI PubMed Central (PMC) Article Datasets - Full-Text Biomedical and Life Sciences Journal Articles on AWS, accessed on 2 December 2026 from https://registry.opendata.aws/ncbi-pmc. NLM is the source of the data. This project is not endorsed by NLM, NIH or HHS.*
