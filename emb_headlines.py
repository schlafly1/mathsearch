"""nomic-embed-text embeddings of PaperLib headline theorems (docstring starts with **Name**) plus megatheorems/corollaries -> $VERDICT_DATA/emb/h_<k>.npy/.json
Resumable (skips finished chunks). Text = 'search_document: <headline> : <docstring> <statement>' (<= 600 chars)."""
import sqlite3, json, os, time, urllib.request, numpy as np, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from llm import OLL
from config import EMBED_MODEL, PLDB, HEMB

if __name__ == "__main__":
    D = HEMB; CH = 4096
    os.makedirs(D, exist_ok=True)
    c = sqlite3.connect(f"file:{PLDB}?mode=ro", uri=True)
    q = ("select id, fullname, doc, stmt from decl where kind in ('theorem','lemma','megatheorem') and private=0 and "
         "((doc like '**%') or mega=1 or mega_cor=1) order by id")
    rows = [(i, "search_document: " + " ".join(((d or "")[:400] + " " + (s or "")).split())[:600]) for i, f, d, s in c.execute(q)]
    print(len(rows), "docs", flush=True)
    def emb(batch):
        for k in range(6):
            try:
                req = urllib.request.Request(OLL + "/api/embed", json.dumps({"model": EMBED_MODEL, "input": batch, "truncate": True, "keep_alive": "30m", "options": {"num_ctx": 2048}}).encode(), {"Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]
            except Exception as e:
                print("retry", e, flush=True); time.sleep(20 * (k + 1))
        raise RuntimeError("embed failed")
    W, NW = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
    for k in range(0, len(rows), CH):
        n = k // CH
        if n % NW != W or os.path.exists(D + f"h_{n}.npy"): continue
        t = time.time(); part = rows[k:k + CH]; V = []
        for b in range(0, len(part), 64): V += emb([x[1] for x in part[b:b + 64]])
        V = np.array(V, np.float32); V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
        json.dump([x[0] for x in part], open(D + f"h_{n}.json", "w")); np.save(D + f"h_{n}.npy", V.astype(np.float16))
        print(time.strftime("%H:%M:%S"), "chunk", n, "of", (len(rows) - 1) // CH, round(time.time() - t, 1), "s", flush=True)
    if all(os.path.exists(D + f"h_{n}.npy") for n in range((len(rows) + CH - 1) // CH)): open(D + "DONE", "w").write("ok")
    print("WORKER_DONE", flush=True)
