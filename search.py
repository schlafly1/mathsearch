"""Unified retrieval for the verdict tool: PaperLib (paperlib.sqlite FTS + nomic embeddings of megatheorems/corollaries and module docstrings)
plus Mathlib / Batteries / other indexed repos (premises FTS + nomic embeddings over decls.sqlite).
Every hit is a dict with source, fullname, module, path, line, statement, doc, flags and a GitHub link. Results of several queries are fused with
reciprocal-rank fusion; near-duplicates (same statement text up to the name) are collapsed into one group."""
import sqlite3, re, json, glob, threading, hashlib, numpy as np, sys, os, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import (PLDB, PLEMB, FTS, DECLS, IDX, DOCIDX, HEMB, AEMB, FP_SHA, ML_SHA,
                    REPOS_META, OLL, PAPDECL, PAPEMB, PAPERIDX, EMBED_MODEL)
_OLLAMA_UP = {}
def ollama_up(timeout=5):
    """True if the Ollama server at OLLAMA_URL answers /api/tags within `timeout` seconds (checked once per process)."""
    if "v" not in _OLLAMA_UP:
        try: urllib.request.urlopen(OLL + "/api/tags", timeout=timeout).read(); _OLLAMA_UP["v"] = True
        except Exception as e: _OLLAMA_UP["v"] = False; _OLLAMA_UP["err"] = str(e)
    return _OLLAMA_UP["v"]
def _eq(q):
    """nomic-embed-text query embedding."""
    import time
    def once():
        req = urllib.request.Request(
            OLL + "/api/embed",
            json.dumps({"model": EMBED_MODEL, "input": ["search_query: " + q[:2000]],
                        "truncate": True, "options": {"num_ctx": 2048}}).encode(),
            {"Content-Type": "application/json"})
        v = np.array(json.load(urllib.request.urlopen(req, timeout=120))["embeddings"][0], np.float32)
        return v / (np.linalg.norm(v) + 1e-9)
    for k in range(6):
        try: return once()
        except Exception: time.sleep(10 * (k + 1))
    return once()
SKIP_REPOS = {"atlas-lean", "NavierStokesAndEuler", "LeanCore",  # auto-generated / unvetted corpora (as in the agent)
              "mathematics_in_lean", "math2001", "GlimpseOfLean", "formalising-mathematics-2024", "NNG4", "verbose-lean4"}  # teaching repos: exercises with sorry
REPOS = {"Mathlib": ("https://github.com/leanprover-community/mathlib4", ML_SHA, "Mathlib/")}
if os.path.isfile(REPOS_META):
    for l in open(REPOS_META):
        p = l.rstrip("\n").split("\t")
        if len(p) >= 3: REPOS[p[0]] = (p[1], p[2], "")
_lock = threading.Lock(); _C = {}
def safe_eq(q):
    try: return _eq(q)
    except Exception: return None
def _load(prefix_vec, prefix_meta, d, dtype=np.float16):
    fs = sorted(glob.glob(d + prefix_vec + "_*.npy"), key=lambda s: int(re.findall(r"(\d+)\.npy$", s)[0]))
    ids, vs = [], []
    for f in fs:
        k = re.findall(r"(\d+)\.npy$", f)[0]; ids += json.load(open(d + f"{prefix_meta}_{k}.json")); vs.append(np.load(f).astype(dtype))
    return np.array(ids, np.int64), (np.concatenate(vs) if vs else np.zeros((0, 768), dtype))
EMB_DTYPE = np.float16   # lookup.py sets float32 (about 4x faster scoring, ~1.8 GB RAM) unless VERDICT_EMB_F16=1
def emb_sets():
    with _lock:
        if not _C:
            _C["pl"] = _load("vec", "meta", PLEMB, EMB_DTYPE); _C["mod"] = _load("mod", "mod", PLEMB, EMB_DTYPE); _C["a"] = _load("vec", "meta", AEMB, EMB_DTYPE)
        n = len(glob.glob(HEMB + "h_*.npy"))
        if _C.get("hn") != n: _C["h"] = _load("h", "h", HEMB, EMB_DTYPE); _C["hn"] = n   # headline embeddings (may still be growing)
        n = len(glob.glob(PAPEMB + "p_*.npy"))
        if _C.get("pn") != n: _C["p"] = _load("p", "p", PAPEMB, EMB_DTYPE); _C["pn"] = n   # paper-theorem embeddings (optional)
    return _C
def toks(q): return [t for t in re.findall(r"[\w'₀-₉]+", re.sub(r"['’]s\b", "", q)) if len(t.strip("'")) > 1][:40]
STOP = set("the a an of and or for to in on with by is are be that this any every all some each its it as at from let then if where which there such".split())
_DF = {}; _dflock = threading.Lock()
def ftsq(q, conn=None, ndocs=1, maxfrac=0.03, keep=12):
    """OR-query of the query's informative tokens: drop stopwords and tokens in > maxfrac of documents (they make FTS5 bm25 very slow
    and add noise); keep at most `keep` rarest tokens"""
    t = []
    for x in toks(q):
        x = x.strip("'")
        if x.lower() not in STOP and x not in t: t.append(x)
    if conn is not None and t:
        key = id(conn); df = []
        for x in t:
            k = (key, x.lower())
            with _dflock: v = _DF.get(k)
            if v is None:
                r = conn.execute("select doc from temp.v where term=?", (x.lower(),)).fetchone(); v = r[0] if r else 0
                with _dflock: _DF[k] = v
            df.append((v, x))
        good = [x for v, x in sorted(df) if 0 < v <= maxfrac * ndocs]
        if not good: good = [x for v, x in sorted(df) if 0 < v <= 0.15 * ndocs][:2]  # never fall back to near-universal tokens
        t = good[:keep]
    return " OR ".join('"' + x.replace('"', "") + '"' for x in t) if t else None
def link(src, path, line):
    if src == "PaperLib": return f"https://github.com/google-deepmind/formal-papers/blob/{FP_SHA}/{path}#L{line}"
    if src in REPOS:
        url, sha, pre = REPOS[src]
        if "github.com" in url: return f"{url}/blob/{sha}/{pre}{path}#L{line}"
    return None
def paper_source(pid): return f"paper arXiv:{pid}" if re.match(r"^(\d{4}\.\d{4,5}|[a-z\-]+(\.[A-Z]{2})?/\d{7})$", pid) else f"paper {pid}"
def is_paper(src): return src.startswith("paper ")
STD_AX = {"propext", "Classical.choice", "Quot.sound"}
def paper_axiom_status(h):
    """(status, note, megatheorems) for a hit from a paper repo, from the paper's formalization.yaml (`status.axioms`, `sorry_count`) and the theorem's own
    textual megatheorem dependencies. status: standard | megatheorem | sorry | unchecked. Paper-level standard-only axioms imply every theorem in the paper
    is axiom-clean; otherwise the theorem's own dependence is only approximated by the source scan."""
    p = h.get("paper") or {}
    axs = [a for a in (p.get("axioms") or "").split(",") if a]; nonstd = [a for a in axs if a not in STD_AX]
    megas = h.get("megas") or []
    if h.get("sorry"): return "sorry", "its proof contains sorry", []
    if not nonstd and not p.get("sorry_count"): return "standard", "paper's formalization.yaml declares standard axioms only (paper-level, not a per-theorem kernel check)", []
    if megas: return "megatheorem", "text scan: depends on " + ", ".join(megas[:4]) + (" ..." if len(megas) > 4 else ""), megas
    if not nonstd: return "unchecked", f"paper has {p.get('sorry_count')} sorry(s); this theorem's own proof is not verified", []
    bad = [a for a in nonstd if a != "sorryAx"] or nonstd
    return "unchecked", "paper declares non-standard axioms " + ", ".join(a.replace(".megatheoremAx", "") for a in bad[:3]) + (" ..." if len(bad) > 3 else "") + "; this theorem's own dependence is not verified", []
STMT_HEAD = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|public|nonrec)\s+)*(?:theorem|lemma|megatheorem)\s+\S+\s*", re.S)
def body(stmt): return " ".join(STMT_HEAD.sub("", stmt or "").split())
def dupkey(stmt): return hashlib.md5(re.sub(r"\s+", "", body(stmt)).encode()).hexdigest()[:16] if len(body(stmt)) > 25 else None
JUNK = re.compile(r"witness|example|_def$|_apply$|_fin_(?:two|three|four|five|six|seven)\b|_zmod_three|nonvacu", re.I)
class Searcher:
    def __init__(self, use_emb=True):
        def ro(path):
            if not path or not os.path.isfile(path): return None
            return sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        self.pl = ro(PLDB); self.fts = ro(FTS); self.dec = ro(DECLS); self.idx = ro(IDX); self.doc = ro(DOCIDX)
        if self.pl is None:
            raise FileNotFoundError(f"PaperLib index not found at {PLDB}. Set PAPERLIB_DB, or get the indexes: ./build_indexes.sh --download-indexes (prebuilt, from Hugging Face) or ./build_indexes.sh (rebuild). See README Quick start.")
        if use_emb and not ollama_up():
            print(f"warning: Ollama is not reachable at {OLL} ({_OLLAMA_UP.get('err')}); continuing with keyword (BM25) search only, as with --no-emb. "
                  "Set OLLAMA_URL, or see README Troubleshooting.", file=sys.stderr)
            use_emb = False
        self.use_emb = use_emb
        self.pap = ro(PAPDECL); self.paperinfo = {}; self.psha = {}
        if self.pap is not None:
            self.pap.execute("create virtual table if not exists temp.v using fts5vocab(main, pp, row)")
            self.n_pap = self.pap.execute("select count(*) from pdecl").fetchone()[0]
            self.psha = dict(self.pap.execute("select k, v from pmeta where k like 'sha-%'"))
            pi = ro(PAPERIDX)
            if pi is not None:
                for pid, dr, title, axs, sc in pi.execute("select pid, dir, title, axioms, sorry_count from paper"): self.paperinfo[(pid, dr)] = {"pid": pid, "title": title, "axioms": axs or "", "sorry_count": sc}
        self.pl.execute("create virtual table if not exists temp.v using fts5vocab(main, p, row)")
        if self.fts:
            self.fts.execute("create virtual table if not exists temp.v using fts5vocab(main, p, row)")
        if self.doc:
            self.doc.execute("create virtual table if not exists temp.v using fts5vocab(main, d, row)")
            self.n_doc = self.doc.execute("select count(*) from d").fetchone()[0]
        else:
            self.n_doc = 1
        self.n_pl = self.pl.execute("select count(*) from decl").fetchone()[0]
        self.n_fts = self.fts.execute("select count(*) from p").fetchone()[0] if self.fts else 1
    def fq_pl(self, q): return ftsq(q, self.pl, self.n_pl)
    def fq_fts(self, q): return ftsq(q, self.fts, self.n_fts) if self.fts else None
    # ---- hit constructors
    def pl_hit(self, i):
        r = self.pl.execute("select fullname, module, path, line, stmt, kind, mega, mega_cor, doc, private from decl where id=?", (int(i),)).fetchone()
        if not r or r[9] or r[5] not in ("theorem", "lemma", "megatheorem"): return None
        return {"source": "PaperLib", "fullname": r[0], "module": r[1], "path": r[2], "line": r[3], "stmt": r[4] or "", "kind": r[5],
                "mega": bool(r[6]), "mega_cor": bool(r[7]), "doc": (r[8] or "")[:600], "sorry": None, "url": link("PaperLib", r[2], r[3])}
    def repo_hit(self, fullname, repo, path, line, stmt, did=None):
        if repo in SKIP_REPOS: return None
        if did is None and self.idx:
            for x in self.idx.execute("select id, path, line from d where fullname=? and repo=?", (fullname, repo)):
                did = x[0]
                if str(x[2]) == str(line): break
        kw, sorry = "theorem", None
        if did is not None and self.dec:
            r = self.dec.execute("select kw, sorry from decl where id=?", (did,)).fetchone()
            if r: kw, sorry = r[0], bool(r[1])
        mod = (repo + "." + path[:-5].replace("/", ".")) if repo in ("Mathlib", "Batteries") else None
        return {"source": repo, "fullname": fullname, "module": mod, "path": path, "line": line, "stmt": f"{kw} {fullname} {stmt}",
                "kind": kw, "mega": False, "mega_cor": False, "doc": "", "sorry": sorry, "url": link(repo, path, line)}
    def pap_hit(self, i):
        r = self.pap.execute("select pid, repo, year, dir, fullname, kind, module, path, line, stmt, doc, sorry, megas from pdecl where id=?", (int(i),)).fetchone()
        if not r: return None
        pid, repo, year, dr, fn, kind, mod, path, line, stmt, doc, sorry, megas = r
        sha = self.psha.get("sha-" + str(year), "HEAD")
        return {"source": paper_source(pid), "fullname": fn, "module": mod, "path": path, "line": line, "stmt": stmt or "", "kind": kind,
                "mega": False, "mega_cor": False, "doc": (doc or "")[:600], "sorry": bool(sorry), "megas": [m for m in (megas or "").split(",") if m],
                "paper": self.paperinfo.get((pid, dr), {"pid": pid, "title": "", "axioms": "", "sorry_count": None}), "paper_repo": repo,
                "url": f"https://github.com/google-deepmind/{repo}/blob/{sha}/{path}#L{line}"}
    # ---- rankers (each returns ordered list of hits)
    def pl_bm25(self, q, k=15):
        f = self.fq_pl(q)
        if not f: return []
        out = []
        for (i,) in self.pl.execute("select rowid from p where p match ? order by bm25(p, 3.0, 2.0, 1.0) limit 120", (f,)):
            h = self.pl_hit(i)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def pl_doc(self, q, k=15):
        """BM25 over PaperLib docstrings (bold headline weighted 4x): finds named theorems from plain-English claims"""
        if not self.doc: return []
        f = ftsq(q, self.doc, self.n_doc)
        if not f: return []
        out = []
        for (i,) in self.doc.execute("select rowid from d where d match ? order by bm25(d, 4.0, 1.0) limit 80", (f,)):
            h = self.pl_hit(i)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def pl_hemb(self, v, k=12):
        ids, V = emb_sets()["h"]
        if v is None or not len(ids): return []
        s = (V @ v.astype(V.dtype)).astype(np.float32)
        return [h for h in (self.pl_hit(ids[j]) for j in np.argsort(-s)[:k * 2]) if h][:k]
    def pl_emb(self, v, k=6):
        ids, V = emb_sets()["pl"]
        if v is None or not len(ids): return []
        s = (V @ v.astype(V.dtype)).astype(np.float32)
        return [h for h in (self.pl_hit(ids[j]) for j in np.argsort(-s)[:k * 2]) if h][:k]
    def pl_mod(self, q, v, k=10, nmod=25):
        mids, MV = emb_sets()["mod"]; f = self.fq_pl(q)
        if v is None or not len(mids) or not f: return []
        s = (MV @ v.astype(MV.dtype)).astype(np.float32)
        paths = [r[0] for r in (self.pl.execute("select path from moddoc where rowid=?", (int(mids[j]),)).fetchone() for j in np.argsort(-s)[:nmod]) if r]
        ph = ",".join("?" * len(paths)); out = []
        for (i,) in self.pl.execute(f"select rowid from p where p match ? and path in ({ph}) order by bm25(p, 3.0, 2.0, 1.0) limit 80", (f, *paths)):
            h = self.pl_hit(i)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def pap_bm25(self, q, k=15):
        """BM25 over theorems of the formal-papers-2024/25/26 repos (name, docstring, statement, paper title)"""
        if self.pap is None: return []
        f = ftsq(q, self.pap, self.n_pap)
        if not f: return []
        out = []
        for (i,) in self.pap.execute("select rowid from pp where pp match ? order by bm25(pp, 3.0, 2.0, 3.0, 1.0, 1.5) limit 120", (f,)):
            h = self.pap_hit(i)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def pap_emb(self, v, k=10):
        if self.pap is None: return []
        ids, V = emb_sets()["p"]
        if v is None or not len(ids): return []
        s = (V @ v.astype(V.dtype)).astype(np.float32)
        return [h for h in (self.pap_hit(ids[j]) for j in np.argsort(-s)[:k * 2]) if h][:k]
    def repo_bm25(self, q, k=15):
        if not self.fts: return []
        f = self.fq_fts(q)
        if not f: return []
        out = []
        for r in self.fts.execute("select fullname, repo, path, line, stmt from p where p match ? order by bm25(p, 3.0, 2.0, 1.0) limit 150", (f,)):
            h = self.repo_hit(*r)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def repo_emb(self, v, k=15):
        if not self.dec: return []
        ids, V = emb_sets()["a"]
        if v is None or not len(ids): return []
        s = (V @ v.astype(V.dtype)).astype(np.float32); out = []
        for j in np.argsort(-s)[:k * 4]:
            r = self.dec.execute("select fullname, repo, path, line, stmt from decl where id=?", (int(ids[j]),)).fetchone()
            h = r and self.repo_hit(*r, did=int(ids[j]))
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def by_name(self, name):
        """exact (short or full) name lookup in PaperLib and the repo index"""
        out = []; short = name.split(".")[-1]
        for (i, f) in self.pl.execute("select id, fullname from decl where fullname=?", (name,)): out.append(self.pl_hit(i))
        if not out:
            for (i,) in self.pl.execute("select rowid from p where p match ? limit 20", ('fullname:"' + short.replace('"', "") + '"',)):
                h = self.pl_hit(i)
                if h and h["fullname"].split(".")[-1] == short: out.append(h)
        if self.idx and self.dec:
          for (did, repo, fn, path, line) in self.idx.execute("select id, repo, fullname, path, line from d where fullname=? or fullname like ?", (name, "%." + short)):
            if fn.split(".")[-1] != short: continue
            r = self.dec.execute("select stmt from decl where id=?", (did,)).fetchone()
            h = self.repo_hit(fn, repo, path, line, r[0] if r else "", did=did)
            if h: out.append(h)
        return [h for h in out if h][:8]
    def arxiv_mods(self, arxiv):
        """PaperLib modules whose docstring cites this arXiv id (PaperLib docs cite their literature sources)"""
        return [r[0] for r in self.pl.execute("select path from moddoc where doc like ? limit 8", ("%" + arxiv + "%",))]
    def in_paths(self, q, paths, k=10):
        f = self.fq_pl(q)
        if not f or not paths: return []
        ph = ",".join("?" * len(paths)); out = []
        for (i,) in self.pl.execute(f"select rowid from p where p match ? and path in ({ph}) order by bm25(p, 3.0, 2.0, 1.0) limit 60", (f, *paths)):
            h = self.pl_hit(i)
            if h: out.append(h)
            if len(out) >= k: break
        return out
    def search(self, queries, names=(), k=20, arxiv=None):
        """RRF over (query x ranker) lists + exact-name hits; returns up to k duplicate-collapsed groups"""
        lists = []
        ap = self.arxiv_mods(arxiv) if arxiv else []
        for q in queries:
            if ap: lists.append(self.in_paths(q, ap))
        for q in queries:
            v = safe_eq(q) if self.use_emb else None
            lists += [self.pl_bm25(q), self.repo_bm25(q), self.pl_doc(q), self.pap_bm25(q)]
            if v is not None: lists += [self.pl_emb(v), self.pl_mod(q, v), self.repo_emb(v), self.pl_hemb(v), self.pap_emb(v)]
        for n in names:
            try: lists.append(self.by_name(n))
            except sqlite3.Error: pass
        score, hit = {}, {}
        for L in lists:
            for r, h in enumerate(L):
                key = (h["source"], h["fullname"]); w = 0.5 if JUNK.search(h["fullname"]) else 1.0
                score[key] = score.get(key, 0) + w / (60 + r); hit[key] = h
        groups, order = {}, []
        for key in sorted(score, key=lambda x: -score[x]):
            h = dict(hit[key]); h["score"] = round(score[key], 4); d = dupkey(h["stmt"]) or key
            if d not in groups: groups[d] = {"rep": h, "dups": []}; order.append(d)
            else: groups[d]["dups"].append(h)
        out = []
        for d in order[:k]:
            g = groups[d]; mem = [g["rep"]] + g["dups"]
            # representative: prefer Mathlib, then proved PaperLib, then anything; keep the others as duplicates
            pri = lambda h: (h["source"] != "Mathlib", h["source"] != "PaperLib", h["mega"] or h["mega_cor"], -h["score"])
            mem.sort(key=pri); out.append({"rep": mem[0], "dups": mem[1:], "score": max(h["score"] for h in mem)})
        return out
    def dup_names(self, h, limit=12):
        """all PaperLib declarations whose statement text equals this one's (verbatim duplicates under other names)"""
        b = body(h["stmt"])
        if len(b) < 25: return []
        tk = [t for t in toks(b) if not t.isdigit()][:12]
        if not tk: return []
        q = " AND ".join('stmt:"' + t.replace('"', "") + '"' for t in tk)
        out = []
        try:
            for (i,) in self.pl.execute("select rowid from p where p match ? limit 200", (q,)):
                x = self.pl_hit(i)
                if x and x["fullname"] != h["fullname"] and dupkey(x["stmt"]) == dupkey(h["stmt"]): out.append(x)
                if len(out) >= limit: break
        except sqlite3.Error: pass
        return out
if __name__ == "__main__":
    import time; S = Searcher(); t = time.time()
    for g in S.search(sys.argv[1:], k=10):
        h = g["rep"]; print(f"{h['source']:12} {h['fullname']}  (+{len(g['dups'])} dup)  {body(h['stmt'])[:150]}")
    print(time.time() - t, "s")
