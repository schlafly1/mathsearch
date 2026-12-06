"""paperlib/results.csv + console table. Old bake-off goals: LRXP compared with the autoagent qwen L/LR/LRX runs."""
import json, glob, os, csv, collections, re
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PL, A
rows = []
def kind(gid): return {"M": "mathlib", "R": "repo", "X": "cross-repo", "P": "paper", "Q": "paperlib-mega"}[gid[0]]
for f in sorted(glob.glob(PL + "runs/qwen*/*/*.json")):
    d = json.load(open(f)); gid = d["id"]
    rows.append({"id": gid, "kind": kind(gid), "model": d["model"], "arm": d["arm"], "solved": d["solved"], "solved_with_axioms": d.get("solved_with_axioms", False),
                 "mega_axioms": " ".join(d.get("mega_axioms", []) or []), "compiles": d["compiles"], "turns": d.get("n_turns"), "wall_secs": d.get("secs"),
                 "model_secs": d.get("llm_secs"), "searches": sum(t.get("content", "").count("<search>") for t in d["turns"]),
                 "pl_imports": " ".join(x["name"] for x in d.get("pl_imports", [])),
                 "proof_lines": (d.get("proof") or "").count("\n") + 1 if (d["solved"] or d.get("solved_with_axioms")) else "",
                 "self_ref_flag": d.get("self_ref", ""), "llm_errors": sum(1 for t in d["turns"] if "llm_error" in t)})
with open(PL + "results.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
agg = collections.defaultdict(collections.Counter)
for r in rows:
    k = (r["arm"], r["kind"] if r["kind"] in ("paper", "paperlib-mega") else "bake-off")
    agg[k]["n"] += 1; agg[k]["solved"] += r["solved"]; agg[k]["ax"] += r["solved_with_axioms"]; agg[k]["imp"] += bool(r["pl_imports"])
for (arm, grp), c in sorted(agg.items()):
    print(f"{arm:5s} {grp:14s} solved {c['solved']}/{c['n']}  +with-axioms {c['ax']}  runs-with-PaperLib-import {c['imp']}")
by = collections.defaultdict(dict)
for r in rows: by[r["id"]][r["arm"]] = "Y" if r["solved"] else ("A" if r["solved_with_axioms"] else "-")
for f in glob.glob(A + "runs/qwen3.6_35b/*/*.json"):
    d = json.load(open(f))
    if d["id"] in by: by[d["id"]]["old_" + d["arm"]] = "Y" if d["solved"] else "-"
arms = sorted({a for v in by.values() for a in v})
print("\nper goal (Y solved, A solved with megatheorem axioms):\n" + "id   " + " ".join(f"{a:7s}" for a in arms))
for gid in sorted(by): print(f"{gid:4s} " + " ".join(f"{by[gid].get(a, ''):7s}" for a in arms))
