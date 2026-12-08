"""Paths and the Ollama endpoint for the verdict tool.

Environment variables (all optional):

  OLLAMA_URL or OLLAMA_HOST   Ollama base URL (default http://localhost:11434).
                              A host without a scheme gets http:// prepended.
  VERDICT_MODEL               Judge / translator model (default qwen3.6:35b).
  EMBED_MODEL                 Embedding model (default nomic-embed-text).
  GOEDEL_MODEL                Prover model for --formalize (default hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M).
  PAPERLIB_HOME               PaperLib data + Lake project root (default ~/paperlib).
  PAPERLIB_DB, PAPERLIB_EMB, PAPERLIB_PROJ
                              Overrides for paperlib.sqlite, PaperLib embeddings, and the Lake project.
  VERDICT_DATA                Side indexes written by this tool: declidx.sqlite, pldoc.sqlite, emb/, pemb/, paperidx.sqlite,
                              papdecl.sqlite, decls.sqlite, premises.sqlite (default $PAPERLIB_HOME/verdict-data).
  DECLS_SQLITE                Cross-repo / Mathlib declaration index (default $VERDICT_DATA/decls.sqlite).
  PREMISES_SQLITE             FTS5 index over those declarations (default $VERDICT_DATA/premises.sqlite).
  MATHLIB_EMB                 Embeddings of those declarations (default $VERDICT_DATA/memb, or ./autoagent/emb if
                              $VERDICT_DATA/memb does not exist and that older folder does). Old name AUTOAGENT_EMB still works.
  REPOS_META                  TSV of repo, url, sha (a copy is shipped in data/repos_meta.tsv).
  PAPERS_HOME                 Where build_paperidx.py keeps tree-only (sparse, blob-less) clones of google-deepmind/formal-papers-2024/2025/2026
                              (default $PAPERLIB_HOME/papers). Single papers are fetched lazily into them by paper.py (a few MB each).
  PAPERIDX_SQLITE             Paper catalog + megatheorem dependency edges (default $VERDICT_DATA/paperidx.sqlite).
  PAPDECL_SQLITE              Theorems of the paper repos (build_paperdecls.py; for --lookup and verdict; default $VERDICT_DATA/papdecl.sqlite).
  PAPER_EMB                   Embeddings of paper-theorem headlines (default $VERDICT_DATA/pemb).
  PAPER_YEARS                 Comma-separated paper-repo years to index (default 2024,2025,2026).
  PAPERLIB_SHA                formal-papers commit (default 73c76b4ba5589d4214cc55baeacc7d3984d29c86).
"""
import os


def _slash(p):
    p = os.path.abspath(os.path.expanduser(p))
    return p if p.endswith(os.sep) else p + os.sep


def ollama_host():
    h = os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_URL") or "http://localhost:11434"
    if "://" not in h:
        h = "http://" + h
    return h.rstrip("/")


OLL = ollama_host()
JUDGE = os.environ.get("VERDICT_MODEL", "qwen3.6:35b")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")
HERE = os.path.dirname(os.path.abspath(__file__))
FP_SHA = os.environ.get("PAPERLIB_SHA", "73c76b4ba5589d4214cc55baeacc7d3984d29c86")
ML_SHA = os.environ.get("MATHLIB_SHA", "fc4f59e577feb1a4956671bc04ac18aaaf8cd842")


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
def _default_memb():
    env = os.environ.get("MATHLIB_EMB") or os.environ.get("AUTOAGENT_EMB")
    if env:
        return env
    new = os.path.join(VERDICT_DATA, "memb")
    old = os.path.join(HERE, "autoagent", "emb")   # layout before the cleanup; used only if it still exists
    return new if os.path.isdir(new) or not os.path.isdir(old) else old


MEMB = _slash(_default_memb())
AEMB = MEMB   # old name


DECLS = os.path.abspath(os.path.expanduser(os.environ.get("DECLS_SQLITE") or os.path.join(VERDICT_DATA, "decls.sqlite")))
FTS = os.path.abspath(os.path.expanduser(os.environ.get("PREMISES_SQLITE") or os.path.join(VERDICT_DATA, "premises.sqlite")))
REPOS_META = os.path.abspath(os.path.expanduser(os.environ.get("REPOS_META") or os.path.join(HERE, "data", "repos_meta.tsv")))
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
        ("Mathlib/repo embeddings (MATHLIB_EMB)", os.path.join(AEMB, "vec_0.npy"), False),
        ("paper-repo theorems (PAPDECL_SQLITE; optional: ./build_indexes.sh --papers)", PAPDECL, False),
        ("paper-theorem embeddings (PAPER_EMB; optional)", os.path.join(PAPEMB, "p_0.npy"), False),
        ("headline embeddings (HEADLINE_EMB)", os.path.join(HEMB, "h_0.npy"), False),
        ("Lean path file (LEANPATH_FILE)", LEANPATH_FILE, False),
    ]


if __name__ == "__main__":
    print("Ollama:", OLL, "| judge:", JUDGE, "| embed:", EMBED_MODEL)
    for name, path, req in missing_indexes():
        print(f"  {'OK     ' if os.path.exists(path) else 'missing'}  {name}: {path}" + ("  (required)" if req else ""))
