"""Per paper goal: goal state + imported module list -> paperlib/cache/<id>.json/.mods; then oracle (original proof must compile)."""
import sys, json, re, os
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pl_lean import run_lean, PL
def render(g, body):
    return f"import {g['pre_module']}\nimport Mathlib.Tactic.Common\n\n{g['reopen']}\n\n{g['header']}\n{body}\n"
def prep(gid):
    g = json.load(open(PL + f"goals/{gid}.json")); os.makedirs(PL + "cache", exist_ok=True)
    mods = PL + f"cache/{gid}.mods"
    body = "  trace_state\n  sorry\n\nopen Lean in\n#eval show CoreM Unit from do\n  let env ← getEnv\n  IO.FS.writeFile \"" + mods + "\" (String.intercalate \"\\n\" (env.allImportedModuleNames.toList.map toString))\n"
    out, dt, to = run_lean(f"{gid}_prep.lean", render(g, body), 400)
    st = re.split(r"\n?\S*_prep\.lean:\d+:\d+:", out)
    st = [s for s in st if "⊢" in s]; st = st[0].strip() if st else ""
    st = re.sub(r"^\s*(info|trace)\S*:\s*", "", st)
    o2, dt2, to2 = run_lean(f"{gid}_oracle.lean", render(g, g["orig_proof"]) + f"\n#print axioms {g['name']}\n", 400)
    errs = re.findall(r"error[^\n]*", o2)
    ax = re.search(r"depends on axioms: \[(.*?)\]", o2, re.S)
    json.dump({"goal_state": st, "nmods": len(open(mods).read().split("\n")) if os.path.exists(mods) else 0, "secs": dt, "oracle_ok": not errs and not to2,
               "oracle_secs": dt2, "oracle_axioms": " ".join(ax.group(1).split()) if ax else "", "oracle_out": o2[-2000:]}, open(PL + f"cache/{gid}.json", "w"), indent=1)
    return gid, dt, len(st), not errs and not to2, dt2, (errs[:2] if errs else "")
if __name__ == "__main__":
    ids = sys.argv[1:] or sorted(f[:-5] for f in os.listdir(PL + "goals") if re.match(r"^[PQ]\d+\.json$", f))
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(prep, ids): print(*r, flush=True)
