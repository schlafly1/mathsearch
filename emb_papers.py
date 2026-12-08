#!/usr/bin/env python3
"""nomic-embed-text embeddings of the headline theorems of the paper repos (pdecl.hl = 1 in papdecl.sqlite) -> $PAPER_EMB/p_<k>.npy/.json
Resumable (skips finished chunks), same text format as emb_headlines.py. Run several workers with `python3 emb_papers.py W NW` (W = 0..NW-1); use at most 1-2
streams against a shared Ollama server (4+ concurrent streams can stall a shared Ollama server).  Writes $PAPER_EMB/DONE when all chunks exist."""
import sqlite3, json, os, time, urllib.request, numpy as np, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from llm import OLL
from config import PAPDECL, PAPEMB, EMBED_MODEL

if __name__ == "__main__":
    D = PAPEMB; CH = 4096
    os.makedirs(D, exist_ok=True)
    c = sqlite3.connect(f"file:{PAPDECL}?mode=ro", uri=True)
    rows = [(i, "search_document: " + " ".join(((d or "")[:400] + " " + (s or "")).split())[:600])
            for i, d, s in c.execute("select id, doc, stmt from pdecl where hl=1 order by id")]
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
    nch = (len(rows) + CH - 1) // CH
    for n in range(nch):
        k = n * CH
        if n % NW != W or os.path.exists(D + f"p_{n}.npy"): continue
        t = time.time(); part = rows[k:k + CH]; V = []
        for b in range(0, len(part), 64): V += emb([x[1] for x in part[b:b + 64]])
        V = np.array(V, np.float32); V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
        json.dump([x[0] for x in part], open(D + f"tmp_p_{n}.json", "w")); os.replace(D + f"tmp_p_{n}.json", D + f"p_{n}.json")
        np.save(D + f"tmp_p_{n}.npy", V.astype(np.float16)); os.replace(D + f"tmp_p_{n}.npy", D + f"p_{n}.npy")   # .npy last: its existence marks the chunk done
        print(time.strftime("%H:%M:%S"), "chunk", n, "of", nch - 1, round(time.time() - t, 1), "s", flush=True)
    if all(os.path.exists(D + f"p_{n}.npy") for n in range(nch)): open(D + "DONE", "w").write("ok")
    print("WORKER_DONE", flush=True)
