"""results.csv + console table from runs/<model>/{L,LR,LRX}/<id>.json (ignores backup folders)."""
import json, glob, os, csv, collections
from config import A
ARMS = {"L", "LR", "LRX"}
rows = []
for f in sorted(glob.glob(A + "runs/*/*/*.json")):
    parts = f.split("/"); arm = parts[-2]
    if arm not in ARMS: continue
    d = json.load(open(f)); gid = d["id"]
    rows.append({"id": gid, "kind": {"M": "mathlib", "R": "repo", "X": "cross-repo"}[gid[0]], "model": d["model"], "arm": d["arm"],
                 "solved": d["solved"], "compiles": d["compiles"], "turns": d.get("n_turns"), "wall_secs": d.get("secs"),
                 "model_secs": d.get("llm_secs"), "tokens": d.get("tokens"),
                 "searches": sum((t.get("content") or "").count("<search>") for t in d["turns"]),
                 "imports": sum(len(t.get("imports", [])) for t in d["turns"]),
                 "proof_lines": (d.get("proof") or "").count("\n") + 1 if d["solved"] else "",
                 "imported_lines": (d.get("imports") or "").count("\n") if d["solved"] else "",
                 "stalled": any("llm_error" in t for t in d["turns"]),
                 "self_ref_flag": d.get("self_ref", "")})
with open(A + "results.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else []); w.writeheader(); w.writerows(rows)
agg = collections.defaultdict(lambda: collections.Counter())
for r in rows:
    k = (r["model"], r["arm"]); agg[k]["n"] += 1; agg[k]["all"] += r["solved"]; agg[k][r["kind"]] += r["solved"]
    agg[k]["wall"] += r["wall_secs"] or 0; agg[k]["msecs"] += r["model_secs"] or 0
for (m, a), c in sorted(agg.items()):
    print(f"{m:28s} {a:4s} {c['all']:2d}/{c['n']:2d}  M {c['mathlib']}/18 R {c['repo']}/5 X {c['cross-repo']}/3  avg wall {c['wall']/c['n']:.0f}s model {c['msecs']/c['n']:.0f}s")
