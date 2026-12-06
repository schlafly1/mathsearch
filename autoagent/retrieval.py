"""Hybrid premise retrieval: BM25 (SQLite FTS5, copilot/data/premises.sqlite) + nomic-embed-text cosine (emb/).
Mathlib/Batteries hits are filtered to modules actually imported by the goal (cache/<id>.mods), so the target
theorem (whose file is not imported) and later files can never be returned. Other repos only with cross=True."""
import sqlite3, re, json, os, glob, threading, urllib.request, numpy as np
from config import A, DECLS, FTS, OLL
LIB = ("Mathlib", "Batteries")
_lock = threading.Lock(); _E = {}
def load_emb():
    with _lock:
        if "v" not in _E:
            ids, vs = [], []
            for f in sorted(glob.glob(A + "emb/vec_*.npy"), key=lambda s: int(re.findall(r"\d+", s.split("/")[-1])[0])):
                k = f.split("_")[-1][:-4]; ids += json.load(open(A + f"emb/meta_{k}.json")); vs.append(np.load(f).astype(np.float32))
            _E["ids"] = np.array(ids); _E["v"] = np.concatenate(vs) if vs else np.zeros((0, 768), np.float32)
    return _E["ids"], _E["v"]
def embed_query(q):
    import time
    for k in range(6):
        try: return _embed_query(q)
        except Exception: time.sleep(10 * (k + 1))
    return _embed_query(q)
def _embed_query(q):
    req = urllib.request.Request(OLL + "/api/embed", json.dumps({"model": "nomic-embed-text", "input": ["search_query: " + q[:2000]], "truncate": True, "options": {"num_ctx": 2048}}).encode(), {"Content-Type": "application/json"})
    v = np.array(json.load(urllib.request.urlopen(req, timeout=120))["embeddings"][0], np.float32); return v / (np.linalg.norm(v) + 1e-9)
def module_of(repo, path):
    return repo + "." + path[:-5].replace("/", ".") if repo in LIB else None
class Retriever:
    def __init__(self, g, cross=False, use_emb=True):
        self.g, self.cross, self.use_emb = g, cross, use_emb
        self.mods = set(open(A + f"cache/{g['id']}.mods").read().split("\n"))
        self.short = g["name"].split(".")[-1]
        self.file = g["file"]; self.line = int(g.get("line") or 0)
        self.db = sqlite3.connect(DECLS, check_same_thread=False); self.fts = sqlite3.connect(FTS, check_same_thread=False)
        self.seen = set()
    def ok(self, fullname, repo, path, line):
        if not fullname or fullname.split(".")[-1] == self.short: return False
        if repo in LIB:
            if module_of(repo, path) in self.mods: return True
            return repo == "Mathlib" and "Mathlib/" + path == self.file and int(line) < self.line  # earlier lemma in same (copied) file
        return self.cross and repo not in ("atlas-lean", "NavierStokesAndEuler", "LeanCore")
    def bm25(self, query, k, lib=True):
        toks = [t for t in re.findall(r"[\w'₀-₉]+", query) if len(t) > 1][:40]
        if not toks: return []
        q = " OR ".join('"' + t + '"' for t in toks)
        rows = self.fts.execute("select fullname, repo, path, line, stmt from p where p match ? order by bm25(p, 3.0, 2.0, 1.0) limit 400", (q,)).fetchall()
        return [r for r in rows if (r[1] in LIB) == lib and self.ok(*r[:4])][:k]
    def emb(self, query, k, lib=True):
        if not self.use_emb: return []
        ids, V = load_emb()
        if len(ids) == 0: return []
        s = V @ embed_query(query); top = np.argsort(-s)[:3000]
        out = []
        for i in top:
            r = self.db.execute("select fullname, repo, path, line, stmt from decl where id=?", (int(ids[i]),)).fetchone()
            if r and (r[1] in LIB) == lib and self.ok(*r[:4]): out.append(r)
            if len(out) >= k: break
        return out
    def search(self, query, k=12, lib=True, fresh_only=False):
        res, names = [], set()
        a, b = self.bm25(query, k, lib), self.emb(query, k, lib)
        for r in [x for p in zip(a, b) for x in p] + a[len(b):] + b[len(a):]:
            if r[0] in names: continue
            names.add(r[0]); res.append(r)
        return res[:k]
def fmt(rows, other=False):
    out = []
    for f, repo, path, line, stmt in rows:
        s = " ".join((stmt or "").split())[:350]
        out.append(f"- {f} {s}" + (f"   [repo {repo}: {path}:{line}]" if other else ""))
    return "\n".join(out)
