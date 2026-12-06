#!/bin/bash
# clone.sh REPO -> repos/REPO at the SHA in $REPOS_META (or $LEANMATCH_ROOT/reuse/repos_meta.tsv)
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
r=$1; d="$HERE/repos/$r"
if [ -n "${REPOS_META:-}" ]; then
  META="$REPOS_META"
elif [ -n "${LEANMATCH_ROOT:-}" ]; then
  META="$LEANMATCH_ROOT/reuse/repos_meta.tsv"
elif [ -f /workspace/leanmatch/reuse/repos_meta.tsv ]; then
  META=/workspace/leanmatch/reuse/repos_meta.tsv
else
  echo "set REPOS_META or LEANMATCH_ROOT (need repos_meta.tsv)" >&2
  exit 1
fi
[ -d "$d/.git" ] && [ -n "$(ls $d)" ] && exit 0
read -r name url sha n < <(awk -v r="$r" -F'\t' '$1==r' "$META")
mkdir -p $d && cd $d && git init -q && git remote add origin $url 2>/dev/null || true
git fetch -q --depth 1 origin $sha && git checkout -q FETCH_HEAD
