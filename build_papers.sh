#!/usr/bin/env bash
# Optional step: make the theorems of google-deepmind/formal-papers-2024/2025/2026 searchable by --lookup and verdict.
# Needs: paperidx.sqlite (python3 build_paperidx.py), network, ~8 GB disk for the sources + ~5 GB for the indexes. With --embeddings also needs Ollama (nomic-embed-text).
#   ./build_papers.sh [--embeddings] [--no-fetch]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$HERE"
EMB=0; FETCH="--fetch"
for a in "$@"; do case "$a" in --embeddings) EMB=1;; --no-fetch) FETCH="";; esac; done
[[ -f "$(python3 -c 'import config; print(config.PAPERIDX)')" ]] || python3 build_paperidx.py
python3 build_paperdecls.py $FETCH
if [[ $EMB -eq 1 ]]; then python3 emb_papers.py; fi
