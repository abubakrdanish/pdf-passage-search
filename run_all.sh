#!/usr/bin/env bash
# Reproduce everything from scratch: sample + download, extract, index, evaluate, analyse.
# Needs: Docker, Python 3.11+, ~5 GB free disk, network access to pmc-oa-opendata.s3.amazonaws.com.
set -euo pipefail
cd "$(dirname "$0")"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
docker compose up -d --wait

mkdir -p results
: > results/timings.csv
echo "step,seconds" >> results/timings.csv
step() {
  local name=$1; shift
  local t0=$SECONDS
  "$@"
  echo "$name,$((SECONDS - t0))" >> results/timings.csv
}

step download  .venv/bin/python -I scripts/01_sample_download.py --target 2500 --max-bytes 4.8e9
step extract   .venv/bin/python -I scripts/02_extract.py data
step index     .venv/bin/python -I scripts/03_index.py data
step evaluate  .venv/bin/python -I scripts/04_eval.py data
step analyse   .venv/bin/python -I scripts/05_analyze.py data results

# Front end only: a separate 1,924-doc title index for autocomplete (pmc_passages untouched).
.venv/bin/python -I search/build_titles_index.py data

# Ranking stage: a copy of the passage index with an extraction-quality weight
# (pmc_passages untouched), then the ranking comparison and before/after examples.
.venv/bin/python -I search/build_quality_index.py data
.venv/bin/python -I scripts/06_ranking_eval.py data
.venv/bin/python -I scripts/07_ranking_examples.py


# Stage 2: extractor comparison (PREREGISTRATION_STAGE2.md). Classifier frozen: scripts/stage2/classifier.py.
for c in pymupdf_default pymupdf_dehyph pymupdf_fold pymupdf_dehyph_fold pymupdf_sort pdfplumber pdfminer; do
  .venv/bin/python -I scripts/stage2/extract.py "$c"
done
# Docling is ~58x slower per page than PyMuPDF: run on the pre-registered 300-article subsample only.
.venv/bin/python -I scripts/stage2/extract.py docling --keys results/stage2/docling_subsample_keys.txt --workers 1
.venv/bin/python -I scripts/stage2/validate_classifier.py
.venv/bin/python -I scripts/stage2/evaluate.py
.venv/bin/python -I scripts/stage2/dehyph_audit.py

echo
echo "Done. Metrics: results/metrics.json, results/stage2/comparison.json   Search: .venv/bin/python search/search.py --serve"
