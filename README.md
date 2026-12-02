# Can you find what's in your PDFs?

**990 of 1,000 ten-word quotes from publishers' XML were found in the top 10 (Recall@10 0.990, Recall@1 0.951, MRR 0.967), searching 86,308 BM25 passages from 1,924 PubMed Central PDFs.**
**But 213 of those 1,000 quotes (21.3%) did not survive PDF text extraction intact.** Most were line-end hyphenation (114) and ligatures (44); some glyph errors change meaning (`μg/ml` became `mg/ml`). BM25 papered over almost all of it: after manual review, **0 of the 10 misses were ranking failures**. 7 were extraction failures and 3 were text the PDF doesn't contain.
**7 of 1,924 articles (0.4%) are effectively unsearchable** (all image-only scans with no text layer). A further 89 (4.6%), mostly 19th- and early-20th-century scans, have no independent ground truth, so their text quality is only estimated.

> **Stage 2 update: the 21.3% is mostly a default-configuration result, not a property of the PDFs.** With the same PDFs, quotes, chunker and a frozen, held-out-validated classifier, turning on two PyMuPDF settings (de-hyphenation and Unicode folding) cuts it from **213 to 73 of 1,000 (7.3%)**. Docling gets to 4.3% on a 300-article subsample. What survives is the residual that belongs to the PDFs. De-hyphenation is not free: it destroys 11% of the real hyphens it touches (`COVID-19` becomes `covid19`). Details in [Stage 2](#stage-2-which-pdf-extractor-loses-the-least-text). The stage-1 numbers below are unchanged and remain correct for PyMuPDF's default settings.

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
| **Articles with no usable text** (image-only scans with no text layer; no article fell below the whole-article encoding threshold) | **7 of 1,924** | **0.36%** (95% CI 0.18–0.75%) |
| **Quoted content that cannot be found** because of extraction or chunking (born-digital articles, Eval B) | **7 of 1,000** reviewed (9 automatic) | **0.7%** (0.3–1.4%) |
| **Quotes that do not survive extraction verbatim**: wrong for exact-match, phrase search, highlighting, or citation checks that compare strings | **213 of 1,000** | **21.3%** (18.9–24.0%) |
| Articles with **no independent ground truth** (no body text in the XML), mostly historical scans | 89 of 1,924 | 4.6% |

All 7 no-text-layer articles are page images with no text layer. Six come from journals of 1872–1915 and one from 2000, and 5 of the 7 are not flagged as historical OCR in PMC's metadata.

For scanned articles there is no ground truth, so their quality is estimated only by a proxy. The **recognisable-word share** is the fraction of extracted words of 3 or more letters that appear anywhere in the corpus's XML. Articles with text below a threshold:

| Threshold | 0.5 | 0.7 | 0.8 | 0.85 |
|---|---|---|---|---|
| Articles | 0 | 5 | 14 | 23 |

The median is 0.94 for the 82 articles flagged as historical OCR and 0.95 for everything else, so PMC's OCR text layers are mostly usable.

### Characters extracted per page (21,974 pages)

![Characters per page](results/chars_per_page.png)

| p1 | p5 | p10 | p25 | median | p75 | p90 | p99 | mean |
|---|---|---|---|---|---|---|---|---|
| 209 | 815 | 1,304 | 2,260 | 3,413 | 4,591 | 5,754 | 8,202 | 3,507 |

The bad tail: **31 pages extract 0 characters, 56 pages extract fewer than 50, 210 fewer than 200 and 543 fewer than 500**. Not all of these are failures: figure-only pages and short final pages legitimately carry little text. Full histogram in [results/chars_per_page_hist.csv](results/chars_per_page_hist.csv).

> **Erratum (2 Dec 2026).** An earlier version of this README said 8 articles (0.42%) were unsearchable and gave the recognisable-word counts as 1 / 5 / 15 / 27. Those came from an intermediate run. The final ground-truth fix changed the vocabulary behind the recognisable-word share, so one borderline article (exactly 0.500) no longer counts as garbled. The committed `results/metrics.json` and `results/articles.csv` were always correct: 7 articles (0.36%) and 0 / 5 / 14 / 23.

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

## Front end: search-as-you-type

```bash
.venv/bin/python search/search.py --serve        # http://127.0.0.1:8765
```

This is a vanilla HTML/CSS/JS page with no build step or framework. It follows the system's light or dark setting and works at phone width. It is built on top of the measurement above and does not change it: extraction, the `pmc_passages` index, the evaluation and `results/` are untouched.

**What it does.**

- As you type, a dropdown offers matching article titles (choosing one filters the results to that article) and the top 3 passages with the match highlighted.
- Input is debounced (60 ms). A newer request cancels the older one, and a sequence check means a slow older response can never overwrite a newer one.
- The dropdown is fully keyboard-driven: ↑ ↓ to move, Enter to choose, Esc to close.
- Each result shows the highlighted passage, the title, the PMCID (linked to PMC), the page, the BM25 score and the query time.
- **Each result carries an extraction-quality badge** built from this project's own numbers: characters extracted from that page (under 500 is *sparse*, under 200 *poor*), the article's recognisable-word share, and the line-end hyphen breaks and ligature glyphs in the passage. The badge explains itself on hover or tap.
- A corpus panel shows the figures from `results/metrics.json`.

**Prefix approach.**

| | Choice | Why |
|---|---|---|
| Titles | **Completion suggester** in a separate `pmc_titles` index (one input per word offset, so a prefix can start mid-title) | The fastest prefix structure (an in-memory FST) with native fuzzy prefixes, and the title set is tiny. It costs **5.96 MB** of disk (+5.0% on the 119 MB baseline), because each title is stored once per word offset. |
| Passages | **`match_bool_prefix` on the existing `text` field**, no new index | Prefix-matches the last word (max 50 expansions) and needs 0 MB. `search_as_you_type` or edge n-grams over 86,308 passages would have duplicated the largest field several times over to save a few milliseconds the query doesn't need. |

**Typo tolerance.**

- Queries use `fuzziness: AUTO` with `prefix_length: 1`, which is on by default with a toggle on the page. `match_bool_prefix` never fuzzes the word being typed, so a fuzzy `match` is OR-ed in as well.
- "Did you mean" uses the phrase suggester over the corpus vocabulary with `suggest_mode: missing`.
- Tuned on 300 correctly spelt queries and 300 single-typo words drawn from the corpus: the default (`always`) proposed a change for **104 of 300 correct queries** (`minimum` → `maximum`, `Microbial` → `microbiol`), while `missing` proposed **0 of 300** and still fixed **227 of 300** typos (against 242 before).
- In the dropdown a correction is offered only when the typed text matches nothing as a prefix, so a half-typed word (`cirr`) is never "corrected". On 300 realistic prefixes that gives 0 false corrections, down from 153.

**Precision cost, observed.**

- Fuzzy `nuro` now finds 476 passages instead of 0, but BM25 ranks rare expansions highest. The top 9 hits are `Nuno` (an author's name) and `Nurs` (a journal abbreviation), and the first `Neuro` hit is 10th.
- The title completion likewise prefers "Nursing…" (it rewards the 3 shared letters in `nur`). The title dropdown avoids this by looking up titles for the corpus-based correction (`neuro`) first.
- The "Did you mean **neuro**?" line is the fix for the passage results; it is shown, not applied silently.

**Latency (measured).** 300 realistic inputs drawn from the corpus (1–3 words, the last cut mid-word for suggestions; 2–30 characters, median 10). Measured on queries the index had not seen, after 300 different warm-up queries. "Server" is the wall time of the Python endpoint, including the HTTP round trip to OpenSearch. Full table in [search/latency.json](search/latency.json); script [search/bench_latency.py](search/bench_latency.py).

| Path | OpenSearch `took` p50 / p95 | Server p50 / p95 (max) |
|---|---|---|
| Suggestions, typo tolerance **on** (titles + 3 passages + did-you-mean) | 1.5 / 5.1 ms | **3.3 / 7.5 ms** (20.3) |
| Suggestions, typo tolerance **off** | 0 / 2 ms | 1.9 / 3.9 ms (7.2) |
| Full search, top 10, typo tolerance **on** | 2 / 4 ms | 4.0 / 6.1 ms (9.4) |
| Full search, top 10, typo tolerance **off** | 1 / 1 ms | 3.1 / 4.2 ms (5.1) |

- **Cost of typo tolerance:** roughly 2× server time on both paths, about +1.4 ms at p50 for suggestions and +0.9 ms for full search. That's real, but small next to the 100 ms budget.
- **In the browser (measured)** across 39 dropdown updates, the time from the last keystroke to the updated dropdown on screen was **p50 76 ms, p95 80 ms**, of which 60 ms is the deliberate debounce. **This clears the ~100 ms "instant" bar.** With an 80 ms debounce it was p50 97 / p95 100 ms, right at the line, which is why it's 60.
- **Cold start (observed, not benchmarked):** the very first queries after OpenSearch has been idle took 40–60 ms.
- `took` is reported in whole milliseconds, so the sub-millisecond rows read as 0.
- **Hardware:** Apple M4, OpenSearch 3.1.0 in Docker with a 4 GB heap.

**Safety.**

- Passage text reaches the page only through OpenSearch's highlighter with `encoder: html`, so corpus text is escaped and the only markup is the `<mark>` the highlighter adds. The did-you-mean HTML is escaped server-side except for `<em>`, and everything else is set as text.
- The server sends a `Content-Security-Policy` allowing only same-origin scripts and styles, and binds to `127.0.0.1`.

**Files.**

- `search/search.py`: server, CLI and query paths. The CLI's default exact search is unchanged; add `--fuzzy` for typo tolerance.
- `search/index.html`, `search/app.css`, `search/app.js`: the page.
- `search/build_titles_index.py`: builds the title index.
- `search/bench_latency.py`, `search/latency.json`: the latency benchmark and its results.
- `docs/screenshots/frontend_*.png`: screenshots.

## Ranking: fuzziness as a fallback, extraction quality in the score

This section supersedes the front end's "typo tolerance on by default" behaviour. Extraction, `pmc_passages`, Eval B and every number above are unchanged.

**Why.** With typo tolerance always on, `china` ranked a conference-abstract index page first, matched on the surnames `Chia`, `Chin`, `Ching` and `Chiva`. `nuro` did the same with `Nuno` and `Nurs`. Fuzzy expansion matches rare terms, and BM25 scores rare terms highly. Separately, the extraction-quality badge did not affect ranking at all.

**Change 1: fuzziness is a per-term fallback.**

- A query term is expanded with `fuzziness: AUTO` (`prefix_length: 1`) only if it occurs exactly in **fewer than 3 passages** (`FUZZY_FALLBACK_MIN_HITS = 3` in [search/search.py](search/search.py)). Every other term is matched exactly, and a query with nothing to expand is the plain exact `match`, with the same scores as the published baseline.
- **Why 3:** I tested 300 corpus words, each given one synthetic typo, against their 300 correct originals.
  - At 3, **287 of 300** typos fall back and **8 of 300** correct words are fuzzed. Those 8 each occur in at most 2 passages, so exact search would show at most 2 results anyway.
  - At 1 (zero hits only), 277 of 300 fall back. The 10 missed typos collide with *extraction debris*: words like `caried` and `emai` exist as tokens because PDF extraction broke real words.
  - At 10, 27 of 300 correct words are fuzzed to catch 5 more typos.
- **Per term, not per query.** Read literally, "expand only when the exact query returns fewer than N hits" never fires for multi-word queries. The default OR query for `alzhiemer disease` has 7,806 exact hits from `disease` alone, so the literal rule returns generic "disease" pages, while the per-term rule expands only `alzhiemer` and finds Alzheimer's papers. Both are measured below.
- **Same rule in the dropdown.** The word being typed falls back only if fewer than 3 passages contain a word starting with it.
- **Always visible.** When a query falls back, the page says so in one line, in both the dropdown and the results ("Typo tolerance expanded 'nuro' to similar spellings, because it occurs in fewer than 3 passages as typed").

**Change 2: extraction quality multiplies the BM25 score.**

```json
{"function_score": {"query": <the query>,
  "field_value_factor": {"field": "quality_weight", "factor": 1.0, "modifier": "none", "missing": 1.0},
  "boost_mode": "multiply"}}
```

`quality_weight = 0.9 + 0.1 × min(1, page_chars / 500) × min(1, recognisable_share / 0.9)`

- The weight runs from **0.90** (a page that extracted almost nothing, or an article that is mostly unrecognisable words) to **1.00** (a clean page).
- 500 characters is the README's "sparse page" line, and 0.9 sits just below the corpus median recognisable share (0.95).
- **4,623 of 86,308 passages (5.4%)** get a weight below 1, with a minimum of 0.901.
- **Where the field lives:** to avoid touching the published index, it is on a **copy**, `pmc_passages_q` ([search/build_quality_index.py](search/build_quality_index.py)). The copy has the same mapping and ids, plus `page_chars`, `recognisable` and `quality_weight`, and is built from the same `passages.jsonl`, so its BM25 scores are identical. It cost **120.8 MB** of disk and **9 s** to build. `pmc_passages` is unchanged.

**Measured on Eval B** (the same 1,000 phrases and the same hit rule; [scripts/06_ranking_eval.py](scripts/06_ranking_eval.py), output in [results/ranking/](results/ranking/)). Differences are from a paired bootstrap over queries (10,000 resamples, 95% interval):

| Configuration | Recall@1 | Recall@10 | MRR | Queries expanded |
|---|---|---|---|---|
| 1. Exact BM25 (published) | 0.951 | 0.990 | 0.967 | 0 |
| 2. Always fuzzy (front end as first shipped) | **0.854** | **0.970** | **0.899** | 1,000 |
| 3. Per-term fuzzy fallback | 0.949 | 0.990 | 0.966 | 71 |
| 4. Fallback + quality weighting (**shipped**) | 0.949 | 0.990 | 0.966 | 71 |
| *Query-level fallback, instruction read literally* | 0.951 | 0.990 | 0.967 | 0 |
| *Exact BM25 + quality weighting* | 0.951 | 0.990 | 0.967 | 0 |
| *Fallback + 3× stronger weighting (0.70–1.00)* | 0.949 | 0.990 | 0.966 | 71 |

- **Always-fuzzy was harmful, and measurably so.** Recall@1 fell 9.7 points (95% CI −11.7 to −7.7) and MRR fell 0.068: 128 queries got worse and 11 better. The typo tolerance shipped in the front-end stage cost ranking quality on ordinary queries.
- **The fallback is indistinguishable from exact BM25** (R@1 −0.002, CI −0.005 to 0.000). Only 2 of 1,000 targets moved, each from rank 1 to 2, because a rare correct word (`normalisations`, `universitary`) occurs in fewer than 3 passages and was fuzzed. None of the 71 expansions improved a rank: the expanded terms are rare real words, names, German and Chinese text, and per-term fuzziness cannot rejoin a word split by a hyphen.
- **The quality weighting does nothing measurable on Eval B.** It moved the target passage in **0 of 1,000** queries, even at 3× strength. It does reorder the top 10 in 31 of 1,000 queries, but never across the target. That is the expected null: with Recall@10 at 0.990, the target's BM25 lead is far larger than a 10% (or 30%) multiplier.

**What Eval B cannot see: top 5 before and after.** "Before" is always-fuzzy; "after" is what ships now. Full tables in [results/ranking/top5_examples.md](results/ranking/top5_examples.md) ([scripts/07_ranking_examples.py](scripts/07_ranking_examples.py)).

- **`china`:** before, the top 3 were conference-abstract index pages matched on `Chia`/`Chin`/`Ching`/`Chiva`. After, all 5 match `China` itself, with 2,222 exact hits and nothing expanded. Remaining issue: the top hit is now a reference list ("Standards Press of China: Beijing" repeated), which is a term-frequency problem these changes don't touch.
- **`neuro`:** before, the top hit matched `Neurol`/`Neuron`; after, every result matches `Neuro`.
- **`nuro`:** unchanged. It has 0 exact hits, so it still falls back, and fuzzy `nuro` still ranks `Nuno` and `Nurs` first. The fallback can't fix a term that genuinely needs fuzzing; the "did you mean neuro" line remains the remedy.
- **`alzhiemer disease`:** after, it expands only `alzhiemer`, and the top 5 are Alzheimer's papers. The literal query-level rule returns generic "disease" pages.
- **`inferred secondary structures of transfer RNAs`:** the answer sits on an **81-character figure page** (weight 0.916). It stays at #1 (score 15.81 against 8.27 for #2), so the weighting does not bury a poor page that holds the answer.
- **`heart`, and the weighting in isolation:** with the fallback held fixed, weighting only swaps two passages tied at 3.25. On `figure legend` it lifts the one clean page from #3 to #1, ahead of 86-, 117- and 227-character figure pages. It breaks ties and does nothing else, which is what it was designed to do.

**Latency** (same method as above, 300 unseen inputs; [results/ranking/latency_stage3.json](results/ranking/latency_stage3.json)):

- **Suggestions:** server p50 2.9 ms, p95 9.2 ms. Up from 7.5 ms at p95, because of two extra small calls: term statistics, and a prefix count for the word being typed.
- **Full search:** p50 2.3 ms, p95 4.1 ms.

Both remain far under the 100 ms budget.

**Screenshots:** [docs/screenshots/ranking_fallback_results_light.png](docs/screenshots/ranking_fallback_results_light.png), [docs/screenshots/ranking_fallback_dropdown_dark.png](docs/screenshots/ranking_fallback_dropdown_dark.png), [docs/screenshots/ranking_china_exact_light.png](docs/screenshots/ranking_china_exact_light.png).

## Stage 2: which PDF extractor loses the least text?

**Question.** Is stage 1's 21.3% a property of the PDFs, or of PyMuPDF's default configuration? And does fixing it introduce new damage?

**Verdict.** **Mostly configuration.** Two PyMuPDF settings take the non-intact rate from **21.3% to 7.3%** (213 → 73 of 1,000; difference −14.0 points, 95% CI −16.4 to −11.7). That is below the pre-registered "less than half of baseline" line (10.65%), so by the rule written before any result, stage 1's headline was a configuration result. About a third of it (73 of 213) survives even with both settings. That residual (spacing, reading order, glyph substitution, headers injected mid-sentence) is the part that belongs to the PDFs.

**Method.** Everything is fixed except extraction:

- the same 1,924 PDFs, with nothing downloaded;
- the same 1,000 Eval B quotes from the publishers' JATS XML;
- stage 1's chunker, unchanged;
- one BM25 index per configuration, using stage 1's mapping.

The comparison was pre-registered in [PREREGISTRATION_STAGE2.md](PREREGISTRATION_STAGE2.md) (SHA-256 recorded before any result in [results/stage2/preregistration.sha256](results/stage2/preregistration.sha256); not edited since). The baseline reproduces stage 1 **byte for byte**: identical `passages.jsonl` and `pages.jsonl`, 213 of 1,000. Hardware: Apple M4, 24 GB.

**The classifier, fixed first.**

- **What changed.** Stage 1's reading-order rule fired on any 70% token overlap, so it also caught broken encodings, injected headers and XML/PDF wording differences. Version 2 ([scripts/stage2/classifier.py](scripts/stage2/classifier.py)) demands positive evidence. The quote must split into a few verbatim fragments that cover at least 80% of it and are present in the extracted text. Fragments in order with gaps of 20 tokens or fewer count as *inserted text*; larger or out-of-order gaps count as *reading order*; if no such fragments exist, the text is *not in the PDF*. It also adds a local encoding check and a window-level glyph check.
- **How it was built.** Only on development cases: the 42 stage-1 cases already seen, plus 30 new ones.
- **Frozen before validation.** It was frozen (SHA-256 `5e511f14…`, [results/stage2/classifier.sha256](results/stage2/classifier.sha256)) **before** the held-out sample was opened and before any library was compared. It was not changed afterwards.
- **Validation.** 50 held-out cases were labelled by hand before the classifier ran on them. **The classifier agreed on 48 of 50 (96%)**:

| Category (manual) | Cases | Agreed |
|---|---|---|
| Line-end hyphenation | 37 | 37 |
| Ligature / Unicode | 8 | 8 |
| Spacing | 1 | 1 |
| Reading order | 2 | 2 |
| Inserted text | 2 | **0**: both called reading order (a ~22-token page footer and a ~40-token footnote exceed the 20-token gap limit) |

- **Limits of the validation.** It covers PyMuPDF-default output only. The two interruption categories rest on 2 cases each and confuse each other, so read "inserted text" and "reading order" as one family. For pdfplumber, whose default reads two-column pages line by line across both columns, most of that interleaving lands in "inserted text".

**Results, full corpus** (1,000 quotes; differences against the baseline from a paired bootstrap; per-phrase data in [results/stage2/](results/stage2/)):

| Configuration | Version | Not intact | Main failure types | R@1 | R@10 | MRR | Extraction (8 workers) |
|---|---|---|---|---|---|---|---|
| PyMuPDF default (stage 1) | 2.2 | **213 (21.3%)** | hyphenation 114, ligature 44, reading order 14, glyph 11, spacing 9, inserted 9 | 0.951 | 0.990 | 0.967 | 18.5 s (6.6 ms/page) |
| + de-hyphenation | 2.2 | 119 (11.9%) | ligature 47, spacing 21, reading order 14, glyph 11 | 0.957 | 0.989 | 0.970 | 18.3 s |
| + Unicode folding | 2.2 | 170 (17.0%) | hyphenation 114, reading order 14, glyph 11 | 0.953 | 0.992 | 0.969 | 18.1 s |
| **+ both** | 2.2 | **73 (7.3%)** | spacing 21, reading order 14, glyph 11, chunk boundary 9, inserted 9 | **0.960** | 0.991 | **0.973** | 18.2 s |
| `sort=True` | 2.2 | 233 (23.3%) | hyphenation 109, ligature 41, reading order 26, inserted 18 | 0.946 | 0.988 | 0.963 | 18.2 s |
| pdfminer.six | 20260107 | 230 (23.0%) | hyphenation 109, ligature 42, reading order 27, inserted 15, table 10 | 0.947 | 0.983 | 0.962 | 201.7 s (67 ms/page) |
| pdfplumber | 0.11.11 | **789 (78.9%)** | inserted 246, spacing 187, not in text 145, reading order 117 | **0.691** | **0.719** | **0.702** | 320.5 s (109 ms/page) |

- **Settings.** De-hyphenation alone: −9.4 points (CI −11.4 to −7.5). Folding alone: −4.3 (−5.6 to −3.1). `sort=True` is *worse*: +2.0 (+1.2 to +2.9).
- **pdfminer** is slightly worse than PyMuPDF's default: +1.7 points (+0.6 to +2.9).
- **pdfplumber's default** `extract_text()` drops inter-word spaces (`followwithhighlikelihood…`) and reads two-column pages straight across. It loses Recall@10 by 27 points.
- **Retrieval barely moves** for every configuration except pdfplumber. With both settings, R@1 rises 0.009 (CI +0.002 to +0.017) and R@10 shows no detectable difference. This is stage 1's finding again: BM25 tolerates damage that exact strings do not.

**Results, 300-article subsample, including Docling.** Docling 2.155.0, with OCR off (this stage has no OCR) and table structure on, ran at **381 ms/page on one process (58× PyMuPDF)**. So it was run on a pre-registered random 300 of the Eval B articles, and every configuration was re-measured on those same 300 with its own index:

| Configuration | Not intact (of 300) | R@1 | R@10 | MRR |
|---|---|---|---|---|
| PyMuPDF default | 61 (20.3%) | 0.967 | 0.990 | 0.977 |
| PyMuPDF + both | 23 (7.7%) | 0.967 | 0.990 | 0.977 |
| pdfminer.six | 64 (21.3%) | 0.963 | 0.990 | 0.974 |
| pdfplumber | 237 (79.0%) | 0.710 | 0.730 | 0.719 |
| **Docling** | **13 (4.3%)** | **0.987** | **0.997** | **0.991** |

- **Docling vs PyMuPDF + both:** 3.3 points better (95% CI −6.3 to −0.3): better on 15 quotes, worse on 5.
- **Part of that is discarding text** (inferred from what was observed). Docling drops page headers and footers by design, removing most "inserted text" failures. It also returns **13 zero-character pages where PyMuPDF reads text** (one has 1,968 characters), and 0.7% fewer characters overall. A Docling index cannot find that text at all.

**Does de-hyphenation introduce new damage? Yes.** Measured two ways:

| | De-hyphenation alone | Both settings |
|---|---|---|
| Quotes repaired (broken → intact) | 102 | 148 |
| Quotes newly broken (intact → broken) | **8** | **8** |
| Net | +94 | +140 |

- **The 8 newly broken quotes:** 6 are real hyphens joined away (`decision-making`, `AI-VR`, `anti-PD-1`, `single-cell multi-omics`, `host-countries`, `meta-analysis`). The other 2 are chunk boundaries that moved because words were joined.
- **Corpus-wide audit** ([results/stage2/dehyph_audit.json](results/stage2/dehyph_audit.json)): PyMuPDF's rule makes **105,904 joins** in the 1,836 articles with XML text. Of the 93,312 joins the XML can decide, **10,260 (11.0%) destroy a real hyphen**. The most common: `COVID-19` 109, `long-term` 69, `follow-up` 64, `meta-analysis` 61, `SARS-CoV` 53.
  - For ordinary hyphens, **13.3%** of decided joins are wrong.
  - For soft hyphens (U+00AD) it is 2 of 16,393. A soft hyphen is discretionary by definition, so joining it is safe.
- **So:** the net effect on quotes is strongly positive, but de-hyphenation silently rewrites about 1 in 8 genuine compound words. A rule that always joins soft hyphens and checks hard ones against a vocabulary would keep most of the gain. Not tested here.

**Characters per page** (full corpus, 21,974 pages): PyMuPDF (all settings), pdfminer and pdfplumber agree closely.

| | Zero | < 50 | < 200 | < 500 | Median |
|---|---|---|---|---|---|
| PyMuPDF | 31 | 56 | 210 | 543 | 3,413 |
| pdfminer | 30 | 72 | 212 | 544 | 3,409 |
| pdfplumber | 30 | 54 | 199 | 498 | 3,493 |

On the 300-article subsample (3,401 pages), Docling has **13 zero-character pages** where the others have 0, and a heavier low tail (p1 54 characters, against 171 for PyMuPDF).

**Deviations from the pre-registration**, which is left as written:

1. It says configuration B is "A + `TEXT_DEHYPHENATE`". **PyMuPDF 2.2 silently ignores that flag in `"blocks"` mode**; it is honoured only in `"text"` mode. B therefore applies MuPDF's de-hyphenation rule per block. That rule was verified identical (ignoring whitespace) to `get_text("text", flags=TEXT_DEHYPHENATE)` on 2,155 of 2,155 pages from three random samples, so B is PyMuPDF's de-hyphenation.
2. It planned to freeze the classifier after held-out validation. It was frozen earlier, before the held-out cases were opened, which is stricter.

**Files:**

- [scripts/stage2/](scripts/stage2/): the extraction runner, the frozen classifier, review-set builder, validation, evaluation and the de-hyphenation audit.
- [results/stage2/](results/stage2/): comparison, per-phrase categories and ranks, classifier validation, review sheets and the blind labels.
- [results/stage2/not_intact_by_config.png](results/stage2/not_intact_by_config.png): the chart.

## Next

Embeddings are the obvious next project, and they inherit every one of these extraction defects. Cheaper first steps: turn on de-hyphenation, add ICU folding, and re-run this exact measurement.

---

*Data: NIH NLM NCBI PubMed Central (PMC) Article Datasets - Full-Text Biomedical and Life Sciences Journal Articles on AWS, accessed on 2 December 2026 from https://registry.opendata.aws/ncbi-pmc. NLM is the source of the data. This project is not endorsed by NLM, NIH or HHS.*
