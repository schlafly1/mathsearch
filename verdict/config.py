"""Paths and the Ollama endpoint for the verdict tool.

Environment variables (all optional):

  OLLAMA_HOST or OLLAMA_URL   Ollama base URL (default http://127.0.0.1:11434).
                              A host without a scheme gets http:// prepended.
  VERDICT_MODEL               Judge model (default qwen3.6:35b).
  VERDICT_DATA                Side indexes written by this tool: declidx.sqlite, pldoc.sqlite, emb/
                              (default $PAPERLIB_HOME/verdict-data).
  LEANMATCH_ROOT              Tree that contains autoagent/, and optionally copilot/ and reuse/.
                              If unset, the parent of this package is used when it contains autoagent/.
  AUTOAGENT_DIR               autoagent package (default $LEANMATCH_ROOT/autoagent).
  DECLS_SQLITE                Cross-repo / Mathlib declaration index.
  PREMISES_SQLITE             FTS5 index over those declarations.
  REPOS_META                  TSV of repo, url, sha (a copy is shipped in data/repos_meta.tsv).
  PAPERLIB_HOME               PaperLib data + Lake project root (default ~/paperlib).
  PAPERLIB_DB, PAPERLIB_EMB, PAPERLIB_PROJ
                              Overrides for paperlib.sqlite, PaperLib embeddings, and the Lake project.
  PAPERS_HOME                 Where build_paperidx.py keeps tree-only (sparse, blob-less) clones of google-deepmind/formal-papers-2024/2025/2026
                              (default $PAPERLIB_HOME/papers). Single papers are fetched lazily into them by paper.py (a few MB each).
  PAPERIDX_SQLITE             Paper catalog + megatheorem dependency edges (default $VERDICT_DATA/paperidx.sqlite).
  PAPDECL_SQLITE              Theorems of the paper repos (build_paperdecls.py; for --lookup and verdict; default $VERDICT_DATA/papdecl.sqlite).
  PAPER_EMB                   Embeddings of paper-theorem headlines (default $VERDICT_DATA/pemb).
  PAPER_YEARS                 Comma-separated paper-repo years to index (default 2024,2025,2026).
  PAPERLIB_SHA                formal-papers commit (default 73c76b4ba5589d4214cc55baeacc7d3984d29c86).
"""
import os, sys


def _slash(p):
    p = os.path.abspath(os.path.expanduser(p))
    return p if p.endswith(os.sep) else p + os.sep


def ollama_host():
    h = os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434"
    if "://" not in h:
        h = "http://" + h
    return h.rstrip("/")


OLL = ollama_host()
JUDGE = os.environ.get("VERDICT_MODEL", "qwen3.6:35b")
HERE = os.path.dirname(os.path.abspath(__file__))
FP_SHA = os.environ.get("PAPERLIB_SHA", "73c76b4ba5589d4214cc55baeacc7d3984d29c86")
ML_SHA = os.environ.get("MATHLIB_SHA", "fc4f59e577feb1a4956671bc04ac18aaaf8cd842")


def _default_leanmatch_root():
    env = os.environ.get("LEANMATCH_ROOT")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    parent = os.path.abspath(os.path.join(HERE, ".."))
    if os.path.isdir(os.path.join(parent, "autoagent")):
        return parent
    return ""


LEANMATCH_ROOT = _default_leanmatch_root()
AUTOAGENT_DIR = _slash(os.environ.get("AUTOAGENT_DIR") or (os.path.join(LEANMATCH_ROOT, "autoagent") if LEANMATCH_ROOT else os.path.join(HERE, "..", "autoagent")))


def _default_paperlib_home():
    env = os.environ.get("PAPERLIB_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.expanduser("~/paperlib")


PAPERLIB_HOME = _slash(_default_paperlib_home())
PLDB = os.environ.get("PAPERLIB_DB") or os.path.join(PAPERLIB_HOME, "data", "paperlib.sqlite")
PLEMB = _slash(os.environ.get("PAPERLIB_EMB", os.path.join(PAPERLIB_HOME, "emb")))


def _default_paperlib_proj():
    env = os.environ.get("PAPERLIB_PROJ")
    if env:
        return _slash(env)
    for cand in (os.path.join(PAPERLIB_HOME, "proj"), os.path.join(PAPERLIB_HOME, "fp")):
        if os.path.isdir(cand):
            return _slash(cand)
    return _slash(os.path.join(PAPERLIB_HOME, "fp"))


PAPERLIB_PROJ = _default_paperlib_proj()
VERDICT_DATA = _slash(os.environ.get("VERDICT_DATA") or os.path.join(PAPERLIB_HOME, "verdict-data"))
IDX = os.environ.get("DECLIDX_SQLITE") or os.path.join(VERDICT_DATA, "declidx.sqlite")
DOCIDX = os.environ.get("PLDOC_SQLITE") or os.path.join(VERDICT_DATA, "pldoc.sqlite")
PAPERS_HOME = _slash(os.environ.get("PAPERS_HOME") or os.path.join(PAPERLIB_HOME, "papers"))
PAPERIDX = os.environ.get("PAPERIDX_SQLITE") or os.path.join(VERDICT_DATA, "paperidx.sqlite")
PAPDECL = os.environ.get("PAPDECL_SQLITE") or os.path.join(VERDICT_DATA, "papdecl.sqlite")
PAPEMB = _slash(os.environ.get("PAPER_EMB", os.path.join(VERDICT_DATA, "pemb")))
PAPER_YEARS = [y.strip() for y in os.environ.get("PAPER_YEARS", "2024,2025,2026").split(",") if y.strip()]
HEMB = _slash(os.environ.get("HEADLINE_EMB", os.path.join(VERDICT_DATA, "emb")))
AEMB = _slash(os.environ.get("AUTOAGENT_EMB") or os.path.join(AUTOAGENT_DIR, "emb"))


def _from_root(env_name, rel, fallback):
    env = os.environ.get(env_name)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    if LEANMATCH_ROOT and os.path.exists(os.path.join(LEANMATCH_ROOT, rel)):
        return os.path.join(LEANMATCH_ROOT, rel)
    return os.path.join(HERE, fallback)


DECLS = _from_root("DECLS_SQLITE", os.path.join("reuse", "data", "decls.sqlite"), os.path.join("data", "decls.sqlite"))
FTS = _from_root("PREMISES_SQLITE", os.path.join("copilot", "data", "premises.sqlite"), os.path.join("data", "premises.sqlite"))
REPOS_META = _from_root("REPOS_META", os.path.join("reuse", "repos_meta.tsv"), os.path.join("data", "repos_meta.tsv"))
LEANPATH_FILE = os.environ.get("LEANPATH_FILE") or os.path.join(PAPERLIB_HOME, "leanpath.txt")
LAKE_CONFIG = os.environ.get("LAKE_CONFIG") or os.path.join(PAPERLIB_HOME, "lake-config.toml")
LAKE_CACHE_DIR = os.environ.get("LAKE_CACHE_DIR") or os.path.join(PAPERLIB_HOME, "lakecache")
LEAN_TOOLCHAIN = os.environ.get("LEAN_TOOLCHAIN", "leanprover--lean4---v4.36.0")
LEAN = os.environ.get("LEAN_BIN") or os.path.expanduser(f"~/.elan/toolchains/{LEAN_TOOLCHAIN}/bin/lean")


def missing_indexes():
    """Return a list of (name, path, required) for indexes this tool looks for."""
    return [
        ("PaperLib sqlite (PAPERLIB_DB)", PLDB, True),
        ("Mathlib/repo FTS (PREMISES_SQLITE)", FTS, False),
        ("declaration table (DECLS_SQLITE)", DECLS, False),
        ("PaperLib docstring FTS (PLDOC_SQLITE)", DOCIDX, False),
        ("decl side-index (DECLIDX_SQLITE)", IDX, False),
        ("paper catalog + dependency edges (PAPERIDX_SQLITE; for --paper)", PAPERIDX, False),
        ("PaperLib embeddings (PAPERLIB_EMB)", os.path.join(PLEMB, "vec_0.npy"), False),
        ("Mathlib embeddings (AUTOAGENT_EMB)", os.path.join(AEMB, "vec_0.npy"), False),
        ("paper-repo theorems (PAPDECL_SQLITE; optional: ./build_indexes.sh --papers)", PAPDECL, False),
        ("paper-theorem embeddings (PAPER_EMB; optional)", os.path.join(PAPEMB, "p_0.npy"), False),
        ("headline embeddings (HEADLINE_EMB)", os.path.join(HEMB, "h_0.npy"), False),
        ("Lean path file (LEANPATH_FILE)", LEANPATH_FILE, False),
    ]
