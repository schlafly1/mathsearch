#!/usr/bin/env python3
"""Build mathsearch.db: items + FTS5 index + embedding index.
   python ingest.py [--embed ollama|lsa] [--skip-embed]"""
import argparse, hashlib, json, os, sqlite3, sys, time
import numpy as np
import corpus, embed

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("MATHSEARCH_DB", os.path.join(HERE, "mathsearch.db"))
GLOSS = os.path.join(HERE, "data", "gloss.json")   # optional LLM-written plain-English glosses (see gloss.py)

SCHEMA = """
CREATE TABLE items(id INTEGER PRIMARY KEY, source TEXT, kind TEXT, name TEXT, name_tokens TEXT, title TEXT,
  statement TEXT, doc TEXT, gloss TEXT, context TEXT, named TEXT, source_url TEXT, docs_url TEXT, module TEXT);
CREATE VIRTUAL TABLE items_fts USING fts5(name, name_tokens, named, title, statement, doc, gloss, context,
  tokenize = "porter unicode61 remove_diacritics 2");
CREATE TABLE emb(id INTEGER PRIMARY KEY, vec BLOB);
CREATE TABLE emb_cache(h TEXT PRIMARY KEY, vec BLOB);
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
"""

def embed_text(it):
    if it["kind"] == "arxiv-abstract":
        t = f"{it['title']}\n{it['doc']}"
    elif it["kind"] == "writeup":
        t = f"{it['title']}\n{it['doc']}"
    else:  # lean
        t = (f"{it['name']} ({it['name_tokens']})\n{it['named']}\n{it['gloss'] or ''}\n{it['doc']}\n{it['statement']}\n"
             f"[{it['title']}]")
    return t[:1800]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--embed", default=None); ap.add_argument("--skip-embed", action="store_true")
    a = ap.parse_args()
    old_cache = {}
    if os.path.exists(DB):  # keep embedding cache so re-ingests only embed changed text; never touch other files
        c = sqlite3.connect(DB)
        try: old_cache = dict(c.execute("SELECT h, vec FROM emb_cache"))
        except sqlite3.Error: pass
        c.close()
        os.replace(DB, DB + ".prev")
    items = corpus.all_items()
    gloss = json.load(open(GLOSS)) if os.path.exists(GLOSS) else {}
    db = sqlite3.connect(DB); db.executescript(SCHEMA)
    for n, it in enumerate(items, 1):
        it["name_tokens"] = corpus.split_name(it["name"]) if it["kind"].startswith("lean") else ""
        it["gloss"] = gloss.get(it["name"] + "@" + it["source_url"], "")
        db.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (n, it["source"], it["kind"], it["name"], it["name_tokens"], it["title"], it["statement"], it["doc"],
                    it["gloss"], it["context"], it["named"], it["source_url"], it["docs_url"], it["module"]))
        db.execute("INSERT INTO items_fts(rowid,name,name_tokens,named,title,statement,doc,gloss,context) VALUES(?,?,?,?,?,?,?,?,?)",
                   (n, it["name"], it["name_tokens"], it["named"], it["title"], it["statement"], it["doc"], it["gloss"], it["context"]))
        it["id"] = n
    db.commit()
    print(f"{len(items)} items, FTS5 index built")
    if a.skip_embed: return
    e = embed.get_embedder(a.embed)
    texts = [embed_text(i) for i in items]
    if isinstance(e, embed.LSAEmbedder):
        M = e.embed_docs(texts)
    else:
        hs = [hashlib.sha1((e.name + t).encode()).hexdigest() for t in texts]
        todo = [i for i, h in enumerate(hs) if h not in old_cache]
        print(f"embedding {len(todo)} new / {len(hs) - len(todo)} cached texts with {e.name} via {embed.OLLAMA_URL}")
        t0 = time.time()
        new = e.embed_docs([texts[i] for i in todo], progress=lambda d, n: print(f"  {d}/{n} {time.time() - t0:.0f}s", end="\r")) if todo else []
        cache = dict(old_cache)
        for i, v in zip(todo, new): cache[hs[i]] = np.asarray(v, dtype=np.float32).tobytes()
        M = np.stack([np.frombuffer(cache[h], dtype=np.float32) for h in hs])
        db.executemany("INSERT INTO emb_cache VALUES(?,?)", [(h, cache[h]) for h in hs])
        print()
    db.executemany("INSERT INTO emb VALUES(?,?)", [(it["id"], M[k].astype(np.float32).tobytes()) for k, it in enumerate(items)])
    db.executemany("INSERT INTO meta VALUES(?,?)", [("embedder", e.name), ("dim", str(M.shape[1])), ("n_items", str(len(items)))])
    db.commit(); print("done:", e.name, M.shape)

if __name__ == "__main__":
    main()
