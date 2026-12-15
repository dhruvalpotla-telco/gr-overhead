#!/usr/bin/env bash
# One command: download the recording (checksum-checked), build and test the
# GNU Radio OoT module, run the flowgraph, cross-check, rebuild every figure.
#   needs: GNU Radio 3.10 (+ dev files), cmake, g++, python3-numpy, python3-matplotlib
#   optional: pip install pyModeS==3.3.0  (independent cross-check)
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
PY=${PYTHON:-python3}

echo "== 1/6 data"
./scripts/fetch_data.sh

echo "== 2/6 build gr-overhead (installs into ./build/prefix, nothing system-wide)"
mkdir -p build/oot
cmake -S gr-overhead -B build/oot -DCMAKE_INSTALL_PREFIX="$ROOT/build/prefix" \
      -DCMAKE_BUILD_TYPE=Release -Wno-dev > build/cmake.log
cmake --build build/oot -j"$(nproc)" > build/make.log
cmake --install build/oot > build/install.log
SITE=$(find "$ROOT/build/prefix" -type d \( -name site-packages -o -name dist-packages \) | head -1)
export PYTHONPATH="$SITE${PYTHONPATH:+:$PYTHONPATH}"
export GRC_BLOCKS_PATH="$ROOT/build/prefix/share/gnuradio/grc/blocks"

echo "== 3/6 QA tests"
(cd build/oot && ctest --output-on-failure)

echo "== 4/6 flowgraph (.grc -> Python with grcc, then run it)"
grcc -o flowgraphs flowgraphs/adsb_from_recording.grc
mkdir -p results
rm -f results/decoded.jsonl results/decoded.jsonl.summary.json
"$PY" flowgraphs/adsb_from_recording.py -i data/recording.bin -o results/decoded.jsonl

echo "== 5/6 cross-check against the dataset and pyModeS"
"$PY" scripts/check_against_reference.py > /dev/null && echo "all checks passed (results/check.md)"

echo "== 6/6 figures"
"$PY" scripts/make_figures.py
