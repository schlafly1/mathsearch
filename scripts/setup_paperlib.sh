#!/usr/bin/env bash
# Clone formal-papers at $PAPERLIB_SHA, write lake-config.toml and env.sh, run lake update
# and a mappings-only cache fetch, then write leanpath.txt.
#
#   export PAPERLIB_HOME=$HOME/paperlib   # default: $HOME/paperlib
#   ./scripts/setup_paperlib.sh
#
# Needs: git, curl, elan with Lean v4.36.0 (the repo's lean-toolchain pins it), ~15–25 GB free.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
# shellcheck disable=SC1091
# Paths come from config.py so they stay consistent with the Python tools.
eval "$(python3 - <<PY
import os, sys
sys.path.insert(0, "$ROOT")
import config as C
print(f"export PAPERLIB_HOME='{os.path.abspath(C.PAPERLIB_HOME)}'")
print(f"export PAPERLIB_PROJ='{os.path.abspath(C.PAPERLIB_PROJ)}'")
print(f"export PAPERLIB_SHA='{C.FP_SHA}'")
print(f"export LAKE_CONFIG='{C.LAKE_CONFIG}'")
print(f"export LAKE_CACHE_DIR='{C.LAKE_CACHE_DIR}'")
print(f"export LEANPATH_FILE='{C.LEANPATH_FILE}'")
PY
)"
export PATH="${HOME}/.elan/bin:${PATH}"
export LAKE_ARTIFACT_CACHE=true
export RUST_MIN_STACK=8388608

echo "PAPERLIB_HOME=$PAPERLIB_HOME"
mkdir -p "$PAPERLIB_HOME"/{data,emb,lakecache}

FP="$PAPERLIB_HOME/fp"
if [[ ! -d "$FP/.git" ]]; then
  echo "cloning google-deepmind/formal-papers into $FP ..."
  git clone https://github.com/google-deepmind/formal-papers "$FP"
fi
# Need the pinned commit; a shallow clone may not have it yet.
if ! git -C "$FP" cat-file -e "${PAPERLIB_SHA}^{commit}" 2>/dev/null; then
  echo "fetching commit $PAPERLIB_SHA ..."
  git -C "$FP" fetch --depth 1 origin "$PAPERLIB_SHA" || git -C "$FP" fetch origin "$PAPERLIB_SHA" || git -C "$FP" fetch --unshallow || git -C "$FP" fetch origin
fi
git -C "$FP" checkout --detach "$PAPERLIB_SHA"
echo "formal-papers at $(git -C "$FP" rev-parse --short HEAD)"

# Default layout: the clone *is* the Lake project (PAPERLIB_PROJ points at fp unless you created proj/).
if [[ "$(readlink -f "$PAPERLIB_PROJ")" != "$(readlink -f "$FP")" && ! -e "$PAPERLIB_PROJ/lakefile.toml" ]]; then
  mkdir -p "$(dirname "$PAPERLIB_PROJ")"
  ln -sfn "$FP" "$PAPERLIB_PROJ"
  echo "linked $PAPERLIB_PROJ -> $FP"
fi

cp "$HERE/lake-config.toml" "$LAKE_CONFIG"
cat > "$PAPERLIB_HOME/env.sh" <<EOF
export PATH="\$HOME/.elan/bin:\$PATH"
export PAPERLIB_HOME="$PAPERLIB_HOME"
export PAPERLIB_PROJ="$PAPERLIB_PROJ"
export LAKE_CONFIG="$LAKE_CONFIG"
export LAKE_CACHE_DIR="$LAKE_CACHE_DIR"
export LAKE_ARTIFACT_CACHE=true
export RUST_MIN_STACK=8388608
EOF
# shellcheck disable=SC1090
source "$PAPERLIB_HOME/env.sh"

if ! command -v lake >/dev/null; then
  echo "elan/lake not on PATH. Install elan and run: elan default leanprover/lean4:v4.36.0" >&2
  exit 1
fi

cd "$PAPERLIB_PROJ"
PAPERLIB_SHA_FULL="$(git -C "$PAPERLIB_PROJ" rev-parse HEAD 2>/dev/null || echo "$PAPERLIB_SHA")"
echo "lake update (downloads Mathlib, TauCeti, cslib sources at v4.36.0) ..."
lake update
echo "lake cache get --mappings-only (lazy: only module indexes, oleans are fetched on first use) ..."
# formal-papers provides \`lake exe cache\`; plain \`lake cache\` works on recent Lake too.
# Recent Lake needs --repo for a custom endpoint (scope = google-deepmind/formal-papers/tc/<toolchain>).
lake cache get --mappings-only --repo google-deepmind/formal-papers --rev "$PAPERLIB_SHA_FULL" \
  || echo "warning: PaperLib mapping fetch failed; axiom checks will build modules from source (slow)" >&2
lake cache get --mappings-only --service tauceti --package TauCeti --repo TauCetiProject/TauCeti \
  || echo "warning: TauCeti mapping fetch failed (non-fatal)" >&2

python3 "$HERE/write_leanpath.py"
echo "done. (Optional: source $PAPERLIB_HOME/env.sh to run lake commands by hand; verdict itself does not need it.)"
