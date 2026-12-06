"""Retrieval check: for each P/Q goal, query PaperLib with the goal statement (as the agent's first prompt does) and report the rank of
the PaperLib lemma(s) the original proof uses (P: pl_used; Q: the megatheorem). Modes: bm25 only, bm25+embeddings."""
import json, sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_pl as A
res = []
for f in sorted(glob.glob(A.PL + "goals/[PQ][0-9]*.json")):
    gid = os.path.basename(f)[:-5]
    if not os.path.exists(A.PL + f"cache/{gid}.json"): continue
    g, c = A.load_goal(gid); cache = json.load(open(c + ".json"))
    want = g.get("pl_used") or g.get("mega_used") or []
    P = A.PLTool(g, set(open(c + ".mods").read().split("\n")))
    q = g["header"] + "\n" + cache["goal_state"].split("⊢")[-1]
    out = {"id": gid}
    for mode in ("bm25", "hybrid"):
        P.S.use_emb = mode == "hybrid"
        hits = [r[0] for r in P.S.search(q, 30)]
        ranks = [next((i + 1 for i, h in enumerate(hits) if h == w or h.endswith("." + w) or w.endswith("." + h.split(".")[-1]) and h.split(".")[-1] == w.split(".")[-1]), None) for w in want]
        out[mode] = ranks
    res.append(out); print(gid, want, "bm25", out["bm25"], "hybrid", out["hybrid"], flush=True)
def at(k, mode): return sum(1 for r in res if any(x and x <= k for x in r[mode]))
for mode in ("bm25", "hybrid"):
    print(mode, "goals with a used lemma in top-8:", at(8, mode), "top-30:", at(30, mode), "of", len(res))
