"""Build nomic-embed-text index over decls.sqlite (Mathlib+Batteries first, then other repos). Resumable.
Output: $MATHLIB_EMB/meta_<k>.json (ids) + $MATHLIB_EMB/vec_<k>.npy (default $VERDICT_DATA/memb) (float16, normalized). Chunk k = 2048 rows."""
import sqlite3, json, os, sys, time, urllib.request, numpy as np
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import MEMB, DECLS, OLL, EMBED_MODEL

if __name__ == "__main__":
    U = OLL; SRC = DECLS; D = MEMB
    EXCL = ('atlas-lean', 'NavierStokesAndEuler', 'LeanCore')
    c = sqlite3.connect(SRC)
    rows = c.execute(f"select id, fullname, stmt, repo from decl where stmt is not null and repo not in {EXCL} order by (repo not in ('Mathlib','Batteries')), id").fetchall()
    print(len(rows), "rows", flush=True)
    def text(r): return "search_document: " + (r[1] or "") + " : " + " ".join((r[2] or "").split())[:400]
    def emb(batch):
        for t in range(5):
            try:
                req = urllib.request.Request(U + "/api/embed", json.dumps({"model": EMBED_MODEL, "input": batch, "truncate": True, "options": {"num_ctx": 2048}}).encode(), {"Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]
            except Exception as e:
                print("retry", e, flush=True); time.sleep(20)
        raise RuntimeError("embed failed")
    CH = 2048
    def job(k):
        if os.path.exists(D + f"vec_{k}.npy"): return
        part = rows[k * CH:(k + 1) * CH]
        vs = []
        for i in range(0, len(part), 256): vs += emb([text(r) for r in part[i:i + 256]])
        v = np.array(vs, dtype=np.float32); v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
        json.dump([r[0] for r in part], open(D + f"meta_{k}.json", "w"))
        np.save(D + f"vec_{k}.npy", v.astype(np.float16)); print("chunk", k, time.strftime("%H:%M:%S"), flush=True)
    t = time.time()
    with ThreadPoolExecutor(2) as ex: list(ex.map(job, range((len(rows) + CH - 1) // CH)))
    print("done", time.time() - t)
