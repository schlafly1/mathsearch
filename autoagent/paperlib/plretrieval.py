"""PaperLib retrieval: BM25 over $PAPERLIB_HOME/data/paperlib.sqlite FTS (+ nomic embeddings in $PAPERLIB_HOME/emb when present).
PLRetriever extends the autoagent Retriever (Mathlib + other repos) with a PaperLib pool. Every hit is tagged with its source.
Leak guard: decls with the goal's short name are dropped; extra exclusions (full names / modules) can be passed per goal."""
import sqlite3, re, json, os, glob, threading, numpy as np, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from retrieval import Retriever, embed_query, fmt as fmt0
from config import PLDB, PLEMB
_lock = threading.Lock(); _E = {}
def load_pl_emb():
    with _lock:
        if "v" not in _E:
            ids, vs = [], []
            for f in sorted(glob.glob(PLEMB + "vec_*.npy"), key=lambda s: int(re.findall(r"\d+", s.split("/")[-1])[0])):
                k = f.split("_")[-1][:-4]; ids += json.load(open(PLEMB + f"meta_{k}.json")); vs.append(np.load(f))
            _E["ids"] = np.array(ids, dtype=np.int64); _E["v"] = np.concatenate(vs) if vs else np.zeros((0, 768), np.float16)
    return _E["ids"], _E["v"]
_ME = {}
def load_mod_emb():
    with _lock:
        n = len(glob.glob(PLEMB + "mod_*.npy"))
        if _ME.get("n") != n:  # embeddings may still be growing: reload when new chunks appear
            _ME.clear(); _ME["n"] = n
            ids, vs = [], []
            for f in sorted(glob.glob(PLEMB + "mod_*.npy"), key=lambda s: int(re.findall(r"\d+", s.split("/")[-1])[0])):
                k = f.split("_")[-1][:-4]; ids += json.load(open(PLEMB + f"mod_{k}.json")); vs.append(np.load(f))
            _ME["ids"] = np.array(ids, dtype=np.int64); _ME["v"] = np.concatenate(vs) if vs else np.zeros((0, 768), np.float16)
        if "v" not in _ME: _ME["ids"], _ME["v"] = np.zeros(0, np.int64), np.zeros((0, 768), np.float16)
    return _ME["ids"], _ME["v"]
def pl_conn(): return sqlite3.connect(f"file:{PLDB}?mode=ro", uri=True, check_same_thread=False)
class PaperLibSearch:
    def __init__(self, short=None, exclude_names=(), exclude_modules=(), use_emb=True):
        self.db = pl_conn(); self.short = short; self.exn = set(exclude_names); self.exm = set(exclude_modules); self.use_emb = use_emb
    def ok(self, full, module):
        if not full: return False
        if self.short and full.split(".")[-1] == self.short: return False
        return full not in self.exn and module not in self.exm
    def row(self, i):
        return self.db.execute("select fullname, module, path, line, stmt, kind, mega, mega_cor, doc from decl where id=?", (int(i),)).fetchone()
    def bm25(self, query, k):
        toks = [t for t in re.findall(r"[\w'₀-₉]+", query) if len(t) > 1][:40]
        if not toks: return []
        q = " OR ".join('"' + t + '"' for t in toks)
        ids = [r[0] for r in self.db.execute("select rowid from p where p match ? order by bm25(p, 3.0, 2.0, 1.0) limit 300", (q,))]
        out = []
        for i in ids:
            r = self.row(i)
            if r and self.ok(r[0], r[1]): out.append(r)
            if len(out) >= k: break
        return out
    def emb(self, query, k):
        if not self.use_emb: return []
        ids, V = load_pl_emb()
        if len(ids) == 0: return []
        s = V @ embed_query(query).astype(np.float16); top = np.argsort(-s.astype(np.float32))[:600]
        out = []
        for j in top:
            r = self.row(ids[j])
            if r and self.ok(r[0], r[1]): out.append(r)
            if len(out) >= k: break
        return out
    def mod_emb(self, query, k, nmod=25):
        """two-stage semantic search: nomic over module docstrings -> BM25 (query terms) restricted to the top modules"""
        if not self.use_emb or os.environ.get("PL_NO_MODEMB"): return []
        mids, MV = load_mod_emb()
        if len(mids) == 0: return []
        s = (MV @ embed_query(query).astype(np.float16)).astype(np.float32); top = np.argsort(-s)[:nmod]
        paths = [r[0] for r in (self.db.execute("select path from moddoc where rowid=?", (int(mids[j]),)).fetchone() for j in top) if r]
        toks = [t for t in re.findall(r"[\w'₀-₉]+", query) if len(t) > 1][:40]
        if not toks or not paths: return []
        q = " OR ".join('"' + t + '"' for t in toks); ph = ",".join("?" * len(paths))
        ids = [r[0] for r in self.db.execute(f"select rowid from p where p match ? and path in ({ph}) order by bm25(p, 3.0, 2.0, 1.0) limit 200", (q, *paths))]
        out = []
        for i in ids:
            r = self.row(i)
            if r and self.ok(r[0], r[1]): out.append(r)
            if len(out) >= k: break
        return out
    def search(self, query, k=8):
        a, b = self.bm25(query, k), self.emb(query, max(2, k // 4)) + self.mod_emb(query, k); res, seen = [], set()
        for r in [x for p in zip(a, b) for x in p] + a[len(b):] + b[len(a):]:
            if r[0] in seen: continue
            seen.add(r[0]); res.append(r)
        return res[:k]
def fmt_pl(rows):
    out = []
    for f, mod, path, line, stmt, kind, mega, cor, doc in rows:
        s = " ".join((stmt or "").split())
        s = re.sub(r"^(?:(?:private|protected|noncomputable|public)\s+)*(theorem|lemma|def|abbrev|megatheorem|structure|class|instance)\s+\S+\s*", "", s)[:350]
        tag = " [UNPROVED megatheorem: depends on an axiom]" if mega else (" [megatheorem_corollary: depends on an axiom]" if cor else "")
        out.append(f"- {f} ({kind}) {s}   [PaperLib: {mod}]{tag}")
    return "\n".join(out)
if __name__ == "__main__":
    s = PaperLibSearch(use_emb="--emb" in sys.argv)
    for q in [a for a in sys.argv[1:] if a != "--emb"]:
        print("##", q); print(fmt_pl(s.search(q, 8)))
