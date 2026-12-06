"""Shared paths and the Ollama endpoint.

Environment variables (all optional):

  OLLAMA_HOST or OLLAMA_URL   Ollama base URL (default http://127.0.0.1:11434).
                              A host without a scheme gets http:// prepended.
  AUTOAGENT_DIR               This package (default: directory of this file).
  LEANMATCH_ROOT              Sibling experiment tree with copilot/, reuse/, transplant/.
                              If unset and /workspace/leanmatch/copilot exists, that tree is used.
  COPILOT_DIR                 Bake-off Lean project (default $LEANMATCH_ROOT/copilot).
  DECLS_SQLITE                Cross-repo declaration index (default $LEANMATCH_ROOT/reuse/data/decls.sqlite).
  PREMISES_SQLITE             Mathlib FTS index (default $LEANMATCH_ROOT/copilot/data/premises.sqlite).
  REPOS_META                  Repo name/url/sha TSV (default $LEANMATCH_ROOT/reuse/repos_meta.tsv).
  TARGET_NAMES                Mathlib name table (default $LEANMATCH_ROOT/transplant/phase2/data/target_names.tsv).
  PAPERLIB_HOME               PaperLib data + Lake project root (default /srv/paperlib).
  PAPERLIB_DIR, PAPERLIB_DB, PAPERLIB_EMB, PAPERLIB_PROJ
                              Overrides for this package, the sqlite index, embeddings, and the Lake project.
"""
import os


def _slash(p):
    p = os.path.abspath(os.path.expanduser(p))
    return p if p.endswith(os.sep) else p + os.sep


def ollama_host():
    h = os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434"
    if "://" not in h:
        h = "http://" + h
    return h.rstrip("/")


OLL = ollama_host()

HERE = os.path.dirname(os.path.abspath(__file__))
A = _slash(os.environ.get("AUTOAGENT_DIR", HERE))


def _default_leanmatch_root():
    env = os.environ.get("LEANMATCH_ROOT")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    # Original experiment tree, if present on this machine.
    if os.path.isdir("/workspace/leanmatch/copilot"):
        return "/workspace/leanmatch"
    return ""


LEANMATCH_ROOT = _default_leanmatch_root()


def _from_root(env_name, rel, fallback):
    env = os.environ.get(env_name)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    if LEANMATCH_ROOT:
        return os.path.join(LEANMATCH_ROOT, rel)
    return os.path.join(A, fallback)


if os.environ.get("COPILOT_DIR"):
    C = _slash(os.environ["COPILOT_DIR"])
elif LEANMATCH_ROOT:
    C = _slash(os.path.join(LEANMATCH_ROOT, "copilot"))
else:
    C = A  # bake-off goal JSONs are shipped in autoagent/goals/

P = C + "proj" + os.sep

DECLS = _from_root("DECLS_SQLITE", os.path.join("reuse", "data", "decls.sqlite"), os.path.join("data", "decls.sqlite"))
FTS = _from_root("PREMISES_SQLITE", os.path.join("copilot", "data", "premises.sqlite"), os.path.join("data", "premises.sqlite"))
REPOS_META = _from_root("REPOS_META", os.path.join("reuse", "repos_meta.tsv"), os.path.join("data", "repos_meta.tsv"))
TARGET_NAMES = _from_root("TARGET_NAMES", os.path.join("transplant", "phase2", "data", "target_names.tsv"), os.path.join("data", "target_names.tsv"))

PAPERLIB_HOME = _slash(os.environ.get("PAPERLIB_HOME", "/srv/paperlib"))
_pl_default = os.path.join(HERE, "paperlib") if os.path.isdir(os.path.join(HERE, "paperlib")) else HERE
PL = _slash(os.environ.get("PAPERLIB_DIR", _pl_default))
PLDB = os.environ.get("PAPERLIB_DB") or os.path.join(PAPERLIB_HOME, "data", "paperlib.sqlite")
PLEMB = _slash(os.environ.get("PAPERLIB_EMB", os.path.join(PAPERLIB_HOME, "emb")))
PAPERLIB_PROJ = _slash(os.environ.get("PAPERLIB_PROJ", os.path.join(PAPERLIB_HOME, "proj")))
