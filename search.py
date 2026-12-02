#!/usr/bin/env python3
"""python search.py "query" [--mode keyword|semantic|hybrid] [-k 8] [--source mathlib|arxiv|own-sphere-packing] [--json]"""
import argparse, json, os, re, sqlite3, sys, textwrap
import numpy as np
import embed

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("MATHSEARCH_DB", os.path.join(HERE, "mathsearch.db"))
STOP = set("a an the of for in on and or to is are be that this with by as at from it its which whose what how any every all some".split())
W = dict(name=10.0, name_tokens=8.0, named=12.0, title=3.0, statement=2.0, doc=3.0, gloss=1.5, context=1.0)  # bm25 column weights
RRF_K = 60
GLOSS_PRIOR = float(os.environ.get('MATHSEARCH_GLOSS_PRIOR', 1.0))  # LLM-gloss-only items are trusted a bit less than items with a real docstring


def connect():
    if not os.path.exists(DB): sys.exit("mathsearch.db missing - run: python ingest.py")
    return sqlite3.connect(DB)


def fts_query(q):
    terms = [t for t in re.findall(r"[A-Za-z0-9]+", q) if t.lower() not in STOP and len(t) > 1 or t.isdigit()]
    return " OR ".join(f'"{t}"' for t in dict.fromkeys(terms))


def keyword(db, q, n, where="", params=()):
    fq = fts_query(q)
    if not fq: return []
    sql = (f"SELECT items.id FROM items_fts JOIN items ON items.id = items_fts.rowid WHERE items_fts MATCH ? {where} "
           f"ORDER BY bm25(items_fts,{W['name']},{W['name_tokens']},{W['named']},{W['title']},{W['statement']},{W['doc']},{W['gloss']},{W['context']}) LIMIT ?")
    return [r[0] for r in db.execute(sql, (fq, *params, n))]


_M = {}
def matrix(db):
    if "M" not in _M:
        rows = db.execute("SELECT id, vec FROM emb ORDER BY id").fetchall()
        _M["ids"] = np.array([r[0] for r in rows]); _M["M"] = np.stack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        _M["emb"] = dict(db.execute("SELECT k, v FROM meta").fetchall())
    return _M


def semantic(db, q, n, allowed=None):
    m = matrix(db)
    kind = "lsa" if m["emb"]["embedder"].startswith("lsa") else "ollama"
    qv = embed.get_embedder(kind).embed_queries([q])[0]
    sims = m["M"] @ qv
    order = np.argsort(-sims)
    out = []
    for i in order:
        if allowed is not None and int(m["ids"][i]) not in allowed: continue
        out.append(int(m["ids"][i]))
        if len(out) >= n: break
    return out, {int(m["ids"][i]): float(sims[i]) for i in order[:500]}


def rrf(lists, k=RRF_K, weights=None):
    score = {}
    for li, lst in enumerate(lists):
        for r, i in enumerate(lst):
            score[i] = score.get(i, 0) + (weights[li] if weights else 1) / (k + r + 1)
    return sorted(score, key=lambda i: -score[i]), score


def snippet(row, q, width=240):
    text = row["doc"] or row["gloss"] or ""
    if not text: return ""
    terms = {t.lower() for t in re.findall(r"[A-Za-z0-9]+", q) if t.lower() not in STOP}
    sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).replace("a.k.a.", "aka"))
    best = max(sents, key=lambda s: (len({w.lower() for w in re.findall(r"[A-Za-z0-9]+", s)} & terms), -sents.index(s)))
    s = re.sub(r"\s+", " ", best).strip()
    return s if len(s) <= width else s[:width - 1] + "…"


def run(q, mode="hybrid", k=8, source=None, pool=60):
    db = connect(); db.row_factory = sqlite3.Row
    where, params, allowed = "", (), None
    if source:
        where, params = "AND items.source = ?", (source,)
        allowed = {r[0] for r in db.execute("SELECT id FROM items WHERE source=?", (source,))}
    kw = sem = []; sims = {}
    if mode in ("keyword", "hybrid"): kw = keyword(db, q, pool, where, params)
    if mode in ("semantic", "hybrid"):
        try: sem, sims = semantic(db, q, pool, allowed)
        except OSError as e:  # Ollama endpoint / tunnel down
            if mode == "semantic": sys.exit(f"embedding endpoint unreachable ({e}); run ./tunnel.sh or set OLLAMA_URL")
            print(f"[warn] embedding endpoint unreachable ({e}); hybrid falling back to keyword only", file=sys.stderr)
    if mode == "keyword": ids, score = kw, {i: -r for r, i in enumerate(kw)}
    elif mode == "semantic": ids, score = sem, sims
    else:
        ids, score = rrf([kw, sem])
        gl = {r[0] for r in db.execute("SELECT id FROM items WHERE (doc IS NULL OR doc='') AND gloss != ''")}
        score = {i: s * (GLOSS_PRIOR if i in gl else 1.0) for i, s in score.items()}
        ids = sorted(score, key=lambda i: -score[i])
    res = []
    for i in ids[:k]:
        row = db.execute("SELECT * FROM items WHERE id=?", (i,)).fetchone()
        d = dict(row); d["score"] = score.get(i); d["snippet"] = snippet(row, q)
        d["snippet_is_gloss"] = not row["doc"] and bool(row["gloss"]); d["cos"] = sims.get(i)
        d["kw_rank"] = kw.index(i) + 1 if i in kw else None; d["sem_rank"] = sem.index(i) + 1 if i in sem else None
        res.append(d)
    return res


def show(res, mode):
    for r, d in enumerate(res, 1):
        ranks = f"kw#{d['kw_rank'] or '-'} sem#{d['sem_rank'] or '-'}" if mode == "hybrid" else ""
        nm = d['name'] if d['kind'] != 'arxiv-abstract' else d['title']
        cos = f" cos {d['cos']:.2f}" if d.get("cos") else ""
        print(f"{r}. [{d['kind']}] {textwrap.shorten(nm, 120, placeholder='…')}   ({d['source']}; score {d['score']:.3f} {ranks}{cos})")
        if d["statement"]: print("   " + textwrap.shorten(d["statement"], 230, placeholder=" …"))
        if d["snippet"]: print("   " + ("≈ (LLM gloss) " if d["snippet_is_gloss"] else "» ") + d["snippet"])
        print("   " + d["source_url"] + (f"\n   docs: {d['docs_url']}" if d["docs_url"] else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("query"); ap.add_argument("--mode", default="hybrid", choices=["keyword", "semantic", "hybrid"])
    ap.add_argument("-k", type=int, default=8); ap.add_argument("--source", choices=["mathlib", "arxiv", "own-sphere-packing"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = run(a.query, a.mode, a.k, a.source)
    if a.json: print(json.dumps(res, indent=1, ensure_ascii=False))
    else: show(res, a.mode)
