"""Embed PaperLib (nomic-embed-text), low priority: 1 request at a time, batch 64. Resumable.
  python3 pl_emb.py mod    -> $PAPERLIB_HOME/emb/mod_{k}.npy/json   (module docstrings, ids = moddoc rowid)
  python3 pl_emb.py mega   -> $PAPERLIB_HOME/emb/vec_{k}.npy + meta_{k}.json (decl ids; megatheorems + corollaries)
  python3 pl_emb.py main   -> same store, decls named as main results in module docs (stage 2)"""
import sqlite3, json, os, sys, time, urllib.request, numpy as np
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import OLL, PLDB, PLEMB, EMBED_MODEL

if __name__ == "__main__":
    U = OLL; DB = PLDB; D = PLEMB
    os.makedirs(D, exist_ok=True)
    mode = sys.argv[1]; c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    if mode == "mod":
        rows = [(i, "search_document: " + m + " : " + (d or "")[:700]) for i, m, d in c.execute("select rowid, module, doc from moddoc order by rowid")]
        pre, base = "mod_", 0
    else:
        if mode == "mega":
            q = "select id, fullname, doc, stmt from decl where (mega=1 or mega_cor=1) and private=0 order by id"; base = 0
        else:
            q = ("select d.id, d.fullname, d.doc, d.stmt from decl d join moddoc m on d.module=m.module where d.private=0 and d.mega=0 and d.mega_cor=0 "
                 "and d.kind in ('theorem','lemma','def','structure','class','abbrev','inductive') and instr(' '||m.mains||' ', ' '||d.name||' ')>0 order by d.id"); base = 1000
        rows = [(i, "search_document: " + f + " : " + " ".join(((d or "") + " " + (s or "")).split())[:600]) for i, f, d, s in c.execute(q)]
        pre = "vec_"
    print(mode, len(rows), "rows", flush=True)
    def emb(batch):
        for t in range(8):
            try:
                req = urllib.request.Request(U + "/api/embed", json.dumps({"model": EMBED_MODEL, "input": batch, "truncate": True, "keep_alive": "30m", "options": {"num_ctx": 2048}}).encode(), {"Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]
            except Exception as e:
                print("retry", e, flush=True); time.sleep(30)
        raise RuntimeError("embed failed")
    CH = 4096; t0 = time.time()
    for k in range((len(rows) + CH - 1) // CH):
        kk = base + k; vf = D + f"{pre}{kk}.npy"
        if os.path.exists(vf): continue
        part = rows[k * CH:(k + 1) * CH]; vs = []
        for i in range(0, len(part), 64): vs += emb([r[1] for r in part[i:i + 64]])
        v = np.array(vs, dtype=np.float32); v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
        json.dump([r[0] for r in part], open(D + f"{pre.replace('vec', 'meta')}{kk}.json", "w")); np.save(vf, v.astype(np.float16))
        print("chunk", kk, len(part), time.strftime("%H:%M:%S"), round(time.time() - t0), flush=True)
    print("done", round(time.time() - t0), flush=True)
