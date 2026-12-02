# Pre-registration: stage 2, extractor comparison

Written on 2 December 2026, **before any stage-2 result was produced**. This file is not edited after it was written. Anything that turns out to be wrong in it is reported in the stage-2 report and left as written here.

## Question

Is stage 1's headline (213 of 1,000 publisher quotes, **21.3%**, not intact in the extracted text) a property of the PDFs, or of PyMuPDF's default configuration? Does de-hyphenation introduce new damage?

## Fixed

- **Corpus:** the same 1,924 PDFs, `data/raw/` (stage 1, uniform sample of the PMC OA Subset). Nothing is downloaded. 0 of 1,924 are missing.
- **Ground truth:** the same 1,000 Eval B phrases in `data/build/eval_b.jsonl` (10-word windows from the publisher's JATS XML, one per article), unchanged.
- **Chunking:** stage 1's `chunk_page` from `scripts/02_extract.py`, unchanged. Chunks never cross a page; blocks are packed to ≥120 and ≤300 words. Each library's natural text unit is passed in as the "blocks":
  - PyMuPDF: text blocks.
  - pdfminer.six: `LTTextBox`.
  - pdfplumber: lines, since it has no paragraph unit.
  - Docling: document items (paragraphs, headings, list items, captions, table rows).
- **Index per configuration:** stage 1's mapping (standard analyzer, BM25 defaults), one new index per configuration. `pmc_passages` is not touched.
- **Hardware:** Apple M4 (10 cores), 24 GB RAM; OpenSearch 3.1.0 in Docker with a 4 GB heap.

## Libraries and versions

| Config | Library | Version | Settings |
|---|---|---|---|
| A `pymupdf_default` | PyMuPDF (MuPDF 1.28.6) | 2.2 | `get_text("blocks")`, default flags. **Baseline; must reproduce stage 1.** |
| B `pymupdf_dehyph` | PyMuPDF | 2.2 | A + `TEXT_DEHYPHENATE` |
| C `pymupdf_fold` | PyMuPDF | 2.2 | A − `TEXT_PRESERVE_LIGATURES` (ligatures expanded), then Unicode NFKC on the output |
| D `pymupdf_dehyph_fold` | PyMuPDF | 2.2 | B and C together: **the "two settings on" configuration requested** |
| E `pymupdf_sort` | PyMuPDF | 2.2 | A with `sort=True` (blocks reordered top-left to bottom-right). This is the requested separate "PyMuPDF" entry, as decided with the project owner. |
| F `pdfplumber` | pdfplumber (pdfminer.six 20260107) | 0.11.11 | `page.extract_text()`, defaults |
| G `pdfminer` | pdfminer.six | 20260107 | `extract_pages`, default `LAParams()`, `LTTextBox` text |
| H `docling` | Docling (docling-parse 7.28.0, docling-ibm-models 4.0.5, torch 2.15.0) | 2.155.0 | Default PDF pipeline, **`do_ocr=False`** (this stage has no OCR), table structure on |

B and C are added so the effects of de-hyphenation and Unicode folding can be separated. D is the requested combined configuration.

**Docling** measured 0.685 s/page in a 3-PDF feasibility run, against 0.0055 for PyMuPDF; the full corpus would take about 4 hours. It therefore runs on a **random subsample of 300 Eval B articles** (Python `random.Random(20261204)`, sampled from the 1,000 Eval B article keys). **All configurations A–H are also measured on that same 300-article subsample**, each with its own subsample-only index, so Docling is compared only like for like. Docling's number is never put beside the full-corpus numbers as if equal.

## Metrics

- **Primary:** the quote non-intactness rate. This is the share of the 1,000 Eval B phrases whose token sequence (lowercase `\w+`) is not contiguous inside a single passage of the correct article. It is the stage-1 definition: stage 1's 213 of 1,000 = 21.3% counted phrases whose classifier category was not "retrieval", i.e. intact.
- **Secondary:**
  - Recall@1, Recall@10 and MRR@100 on Eval B. Hit rule as in stage 1: a passage from the same article containing ≥80% of the phrase tokens, exact BM25 `match`, top 100.
  - The full failure breakdown from the frozen classifier.
  - Characters per page: percentiles, the bad tail (<50, <200, <500) and zero-character pages.
  - Extraction wall-clock time for the whole corpus. PyMuPDF, pdfplumber and pdfminer use 8 worker processes; Docling's is reported per page on the subsample.
- **Uncertainty:** paired bootstrap over phrases (10,000 resamples), 95% intervals on differences from A. A difference whose interval contains 0 is reported as no detectable difference.

## De-hyphenation, both directions

Compared phrase by phrase, A against B (de-hyphenation alone) and A against D (both settings):

- **Damage repaired:** intact in B (or D) and not intact in A.
- **Damage introduced:** intact in A and not intact in B (or D).

Both counts and the net are reported. Exploratory and secondary: a corpus-wide count of line-end hyphen joins in B where the article's XML contains the hyphenated form (`co-operate`) but not the joined form (`cooperate`), i.e. joins that destroy a real hyphen.

## Classifier

1. Stage 1's rule-based classifier is improved, above all the reading-order rule, using **development cases only**: the 35 cases reviewed in stage 1 (10 misses and 25 sampled defects), plus a new development sample of 30 non-intact baseline cases.
2. A **held-out sample of 50** non-intact baseline (config A) cases is then drawn from the remaining pool (`random.Random(20261205)`). These are labelled manually **before** the improved classifier is run on them. Agreement is reported overall and per category.
3. The classifier file is then **frozen**: its SHA-256 is recorded in the stage-2 report. It is not changed after any library result has been produced. If a change later looks warranted, it is described in the report and not applied.

Limitation, stated in advance: the held-out sample comes from config A only, so agreement on damage types that other libraries produce more often is not validated.

## Verdict rule

The stage-1 headline is called a **configuration result** if configuration D (two settings) removes most of it, i.e. the non-intact rate falls below half of A's. It is called a **property of the PDFs** if every configuration stays at or above three-quarters of A's rate. Anything in between is reported as partly both, with the numbers.
