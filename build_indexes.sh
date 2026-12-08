#!/usr/bin/env bash
# Set up PaperLib / Lake, and get or build the indexes the verdict tool needs. Heavy steps are opt-in.
#
#   export PAPERLIB_HOME=$HOME/paperlib
#   export OLLAMA_URL=http://localhost:11434     # Ollama server (or another host on your network)
#   ./build_indexes.sh              # PaperLib extract + docstring FTS + Mathlib decls/FTS + declidx
#   ./build_indexes.sh --embeddings # also nomic embeddings (needs Ollama; hours)
#   ./build_indexes.sh --setup      # ONLY clone formal-papers + set up the Lake project (scripts/setup_paperlib.sh), then stop
#   ./build_indexes.sh --setup --build   # setup, then build the core indexes (--papers/--embeddings imply --build)
#   ./build_indexes.sh --papers     # also make the theorems of formal-papers-2024/25/26 searchable (~1.3 GB download, ~7.5 GB sources + ~5 GB index; with --embeddings also their embeddings)
#   ./build_indexes.sh --download-indexes [--parts core,emb,papers] [--force]
#                                   # instead of building: download the prebuilt indexes (3.6 GB compressed, 15.5 GB unpacked)
#                                   # from https://huggingface.co/datasets/schlafly/verdict-indexes, verify sha256, unpack into place
#
# See README.md (Quick start) for times and sizes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DO_SETUP=0 DO_EMB=0 DO_PAPERS=0 DO_DOWNLOAD=0 DO_BUILD=0 DL_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --setup) DO_SETUP=1 ;;
    --embeddings|--emb) DO_EMB=1; DO_BUILD=1 ;;
    --papers) DO_PAPERS=1; DO_BUILD=1 ;;
    --build) DO_BUILD=1 ;;
    --download-indexes) DO_DOWNLOAD=1 ;;
    --parts|--download-dir) DL_ARGS+=("$1" "${2:-}"); shift ;;
    --parts=*|--download-dir=*) DL_ARGS+=("$1") ;;
    --force|--keep-archives) DL_ARGS+=("$1") ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option $1" >&2; exit 1 ;;
  esac
  shift
done
export PATH="${HOME}/.elan/bin:${PATH}"
cd "$HERE"
# Export the paths resolved by config.py so every step uses the same locations.
eval "$(python3 - <<PY
import os, sys
sys.path.insert(0, "$HERE")
import config as C
print(f"export PAPERLIB_HOME='{os.path.abspath(C.PAPERLIB_HOME)}'")
print(f"export PAPERLIB_PROJ='{os.path.abspath(C.PAPERLIB_PROJ)}'")
print(f"export PAPERLIB_DB='{C.PLDB}'")
print(f"export DECLS_SQLITE='{C.DECLS}'")
print(f"export PREMISES_SQLITE='{C.FTS}'")
print(f"export VERDICT_DATA='{os.path.abspath(C.VERDICT_DATA)}'")
print(f"export OLLAMA_HOST='{C.OLL}'")
PY
)"
echo "PAPERLIB_HOME=$PAPERLIB_HOME"
echo "PAPERLIB_DB=$PAPERLIB_DB"
echo "DECLS_SQLITE=$DECLS_SQLITE"
echo "VERDICT_DATA=$VERDICT_DATA"
echo "OLLAMA_HOST=$OLLAMA_HOST"

if [[ $DO_SETUP -eq 1 ]]; then
  "$HERE/scripts/setup_paperlib.sh"
fi

if [[ $DO_SETUP -eq 1 && $DO_BUILD -eq 0 && $DO_DOWNLOAD -eq 0 ]]; then
  echo "setup done. Next: ./build_indexes.sh --download-indexes   (prebuilt indexes)   or   ./build_indexes.sh   (build them yourself)"
  exit 0
fi

if [[ $DO_DOWNLOAD -eq 1 ]]; then
  exec python3 "$HERE/scripts/download_indexes.py" "${DL_ARGS[@]}"
fi
if [[ ${#DL_ARGS[@]} -gt 0 ]]; then echo "--parts/--force/--keep-archives/--download-dir need --download-indexes" >&2; exit 1; fi

if [[ ! -d "${PAPERLIB_HOME:-}/fp" && ! -d "$(python3 -c 'import config,os; print(os.path.join(config.PAPERLIB_HOME,"fp"))')" ]]; then
  echo "formal-papers clone not found. Run: ./build_indexes.sh --setup" >&2
  exit 1
fi

EXTRACT="$HERE/scripts/pl_extract.py"
MODDOC="$HERE/scripts/pl_moddoc.py"

echo "=== 1. PaperLib declaration index (paperlib.sqlite, ~6 GB, ~30–90 min) ==="
python3 "$EXTRACT"
echo "=== 2. PaperLib module docstrings ==="
python3 "$MODDOC"

echo "=== 3. PaperLib docstring FTS (pldoc.sqlite, ~10–30 min, 0.5 GB) ==="
python3 "$HERE/build_docidx.py"

echo "=== 4. Mathlib declaration index from the PaperLib Lake packages ==="
python3 "$HERE/scripts/build_mathlib_decls.py"
echo "=== 5. Mathlib FTS (premises.sqlite) ==="
python3 "$HERE/scripts/build_premises.py"
echo "=== 6. decl side-index (declidx.sqlite) ==="
python3 "$HERE/build_declidx.py"
echo "=== 6b. paper catalog + megatheorem dependency edges (paperidx.sqlite; for --paper; ~1 min, ~40 MB download, ~150 MB on disk, no Lean) ==="
python3 "$HERE/build_paperidx.py"

if [[ $DO_PAPERS -eq 1 ]]; then
  echo "=== 6c. paper-repo theorems (papdecl.sqlite; downloads ~1.3 GB, needs ~13 GB disk; ~15 min) ==="
  python3 "$HERE/build_paperdecls.py" --fetch
fi

if [[ $DO_EMB -eq 1 ]]; then
  echo "=== 7. PaperLib megatheorem+corollary embeddings (few min) ==="
  python3 "$HERE/scripts/pl_emb.py" mega
  echo "=== 8. PaperLib module-docstring embeddings (~1–3 h) ==="
  python3 "$HERE/scripts/pl_emb.py" mod
  echo "=== 9. Mathlib declaration embeddings (~1–3 h) ==="
  python3 "$HERE/scripts/emb_mathlib.py"
  echo "=== 10. PaperLib headline embeddings (optional, ~1–3 h, resumable) ==="
  python3 "$HERE/emb_headlines.py"
  if [[ $DO_PAPERS -eq 1 ]]; then
    echo "=== 11. paper-theorem headline embeddings (~200k texts, ~1-2 h on a single GPU box, resumable) ==="
    python3 "$HERE/emb_papers.py"
  fi
fi

echo "indexes ready. Try: python3 verdict.py --help"
