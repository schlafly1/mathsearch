"""Summarize <rundir>/<id>.json -> results/<rundir>.csv + results/<rundir>.md (accuracy per class, mistakes, timing).
  python3 summarize.py [rundir ...]   (default: runs/judge; later dirs override earlier ones)"""
import json, glob, os, csv, statistics as st
import sys

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__)); T = json.load(open(os.path.join(HERE, "testset.json")))
    DIRS = sys.argv[1:] or ["runs/judge"]   # later dirs override earlier ones
    TAG = "_".join(d.strip("/").replace("/", "_").replace("\\", "_") for d in DIRS)
    rows = []
    for t in T:
        fs = [os.path.join(HERE, d, t["id"] + ".json") for d in DIRS if os.path.exists(os.path.join(HERE, d, t["id"] + ".json"))]
        if not fs: continue
        f = fs[-1]
        r = json.load(open(f)); e = (r["evidence"] or [{}])[0]
        ok = r["verdict"] == t["expected"]; ok2 = ok or r["verdict"] in t.get("also_ok", [])
        rows.append({"id": t["id"], "class": t["cls"], "expected": t["expected"], "got": r["verdict"], "correct": int(ok), "acceptable": int(ok2),
                     "evidence": e.get("name", ""), "source": e.get("source", ""), "relation": e.get("relation", ""), "confidence": e.get("confidence", ""),
                     "axioms": (e.get("axioms") or {}).get("status", ""), "secs": r["timing_s"]["total"], "n_cand": r["n_candidates"],
                     "llm_calls": r["llm"].get("calls"), "llm_tokens": r["llm"].get("tokens")})
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", f"{TAG}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    cls = ["paperlib_proved", "conditional", "mathlib", "false", "unknown", "trap"]
    o = ["| class | n | correct | acceptable |", "|---|---|---|---|"]
    for c in cls:
        R = [r for r in rows if r["class"] == c]
        if R: o.append(f"| {c} | {len(R)} | {sum(r['correct'] for r in R)} | {sum(r['acceptable'] for r in R)} |")
    o.append(f"| **all** | {len(rows)} | {sum(r['correct'] for r in rows)} | {sum(r['acceptable'] for r in rows)} |")
    o += ["", "| id | expected | got | evidence (source, relation/conf, axioms) | s |", "|---|---|---|---|---|"]
    for r in rows:
        mark = "" if r["correct"] else (" (ok)" if r["acceptable"] else " ✗")
        o.append(f"| {r['id']} | {r['expected']} | {r['got']}{mark} | {r['evidence']} ({r['source']}, {r['relation']}/{r['confidence']}, {r['axioms']}) | {r['secs']:.0f} |")
    s = [r["secs"] for r in rows]
    o.append(f"\nTime per query: median {st.median(s):.0f} s, mean {st.mean(s):.0f} s, min {min(s):.0f} s, max {max(s):.0f} s.")
    open(os.path.join(HERE, "results", f"{TAG}.md"), "w").write("\n".join(o) + "\n"); print("\n".join(o))
