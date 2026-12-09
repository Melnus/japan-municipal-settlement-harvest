#!/bin/bash
# Layer 1.5 -> Parquet full-conversion driver (routine, established 2026-12-10).
# Resumable: a file whose *-result.json exists is skipped.
# Requires a Python with pyarrow + ijson: set PYTHON, or the format_trial
# venv is used when present.
set -u
cd "$(dirname "$0")/.."
if [ -z "${PYTHON:-}" ]; then
  if [ -x layer15_work/format_trial/venv/bin/python ]; then
    PYTHON=layer15_work/format_trial/venv/bin/python
  else
    PYTHON=python3
  fi
fi
for y in 2020 2021 2022 2023 2024 2025; do
  for kind in main ext; do
    if [ "$kind" = ext ]; then suffix="-ext"; else suffix=""; fi
    res="layer15_parquet/FY$y/index/FY$y$suffix-result.json"
    if [ -f "$res" ]; then echo "[skip] FY$y $kind"; continue; fi
    echo "[run ] FY$y $kind $(date -Is)"
    $PYTHON src/layer15_parquet_convert.py "$y" "$kind" || echo "[FAIL] FY$y $kind"
  done
  s3="layer15_parquet/FY$y/index/FY$y-stage3.json"
  if [ ! -f "$s3" ]; then $PYTHON src/layer15_parquet_stage3.py "$y" || echo "[FAIL] FY$y stage3"; fi
done
echo "ALL DONE $(date -Is)"
