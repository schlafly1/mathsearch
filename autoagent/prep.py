"""Per goal: initial goal state (trace_state) + imported module list -> cache/<id>.json"""
import sys, json, re, os
from concurrent.futures import ThreadPoolExecutor
from leanrun import *
def prep(gid):
    if os.path.exists(A + f"cache/{gid}.json"): return
    g = load(gid)
    mods = A + f"cache/{gid}.mods"
    extra = ""
    body = "  trace_state\n  sorry\n\nopen Lean in\n#eval show CoreM Unit from do\n  let env ← getEnv\n  IO.FS.writeFile \"" + mods + "\" (String.intercalate \"\\n\" (env.allImportedModuleNames.toList.map toString))\n"
    out, dt, to = run_lean(f"{gid}_prep.lean", render(g, body), 400)
    # goal state is between first ':N:M: info:' (or 'trace') and next diagnostic
    out = clean(out)
    st = re.split(r"\n?\S*_prep\.lean:\d+:\d+:", out)[0].strip()
    nm = len(open(mods).read().split("\n")) if os.path.exists(mods) else 0
    json.dump({"goal_state": st, "nmods": nm, "secs": dt, "raw": out[-4000:]}, open(A + f"cache/{gid}.json", "w"), indent=1)
    print(gid, dt, nm, len(st), flush=True)
ids = sys.argv[1:] or sorted(f[:-5] for f in os.listdir(C + "goals"))
with ThreadPoolExecutor(3) as ex: list(ex.map(prep, ids))
