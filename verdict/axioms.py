"""Kernel axiom check (`#print axioms`) for PaperLib / Mathlib / Batteries declarations, cached in cache/axioms.json.
PaperLib modules are lazily fetched as prebuilt oleans (`lake build MODULE` in $PAPERLIB_PROJ). Other repos are not built here -> 'unchecked'."""
import json, os, re, subprocess, time, signal, threading, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import PAPERLIB_PROJ, LAKE_CONFIG, LAKE_CACHE_DIR, LEAN, LEANPATH_FILE, HERE
P = PAPERLIB_PROJ if PAPERLIB_PROJ.endswith(os.sep) else PAPERLIB_PROJ + os.sep
CF = os.path.join(HERE, "cache", "axioms.json")
OK = {"propext", "Classical.choice", "Quot.sound"}
_lock = threading.Lock()

def lean_env():
    env = dict(os.environ, PATH=os.path.expanduser("~/.elan/bin:") + os.environ.get("PATH", ""),
               LAKE_CONFIG=LAKE_CONFIG, LAKE_CACHE_DIR=LAKE_CACHE_DIR, LAKE_ARTIFACT_CACHE="true",
               RUST_MIN_STACK="8388608")
    if os.path.isfile(LEANPATH_FILE):
        env["LEAN_PATH"] = open(LEANPATH_FILE).read().strip()
    return env

def run_lean(fname, text, timeout=300):
    os.makedirs(os.path.join(P, "AutoP"), exist_ok=True)
    path = os.path.join(P, "AutoP", fname)
    open(path, "w").write(text)
    t = time.time()
    pr = subprocess.Popen([LEAN, os.path.join("AutoP", fname)], cwd=P, env=lean_env(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out, _ = pr.communicate(timeout=timeout); to = False
    except subprocess.TimeoutExpired:
        os.killpg(pr.pid, signal.SIGKILL); out, _ = pr.communicate(); out = (out or "") + "\n[TIMEOUT]"; to = True
    return out, round(time.time() - t, 1), to

_blk = threading.Lock()
def lake_build(targets, timeout=1800):
    with _blk:
        t = time.time()
        r = subprocess.run(["lake", "build", "-q"] + list(targets), cwd=P, env=lean_env(),
                           capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stdout + r.stderr)[-4000:], round(time.time() - t, 1)

def _load():
    try: return json.load(open(CF))
    except Exception: return {}

def _save(c):
    os.makedirs(os.path.dirname(CF), exist_ok=True)
    tmp = CF + ".tmp"; json.dump(c, open(tmp, "w"), indent=1); os.replace(tmp, CF)

def classify(axs):
    extra = [a for a in axs if a not in OK]
    mega = [a for a in extra if a.endswith("megatheoremAx")]; sorry = [a for a in extra if a == "sorryAx"]
    other = [a for a in extra if a not in mega and a not in sorry]
    status = "standard" if not extra else ("sorry" if sorry else ("megatheorem" if mega and not other else "other"))
    return {"status": status, "axioms": axs, "megatheorems": [a[: -len(".megatheoremAx")] for a in mega], "other": other + sorry}

def check(h):
    """h: hit dict from search.py. Returns {'status': standard|megatheorem|sorry|other|unchecked|error, 'axioms': [...], ...}"""
    key = f"{h['source']}::{h['fullname']}"
    with _lock:
        c = _load()
        if key in c: return c[key]
    if h["source"].startswith("paper "):
        # paper-repo theorem: not built here; use the paper's declared axioms (formalization.yaml) plus the theorem's textual megatheorem dependencies
        from search import paper_axiom_status
        st, note, megas = paper_axiom_status(h)
        res = {"status": st, "axioms": [], "megatheorems": megas, "other": ["sorryAx (own proof)"] if st == "sorry" else [], "checked": note if st == "standard" else "formalization.yaml + source scan: " + note}
        return res   # not cached: depends on the paper index, which can be rebuilt
    if h["source"] == "PaperLib" or h["source"] in ("Mathlib", "Batteries"):
        mod = h["module"]; t = time.time()
        if not mod:
            return {"status": "error", "axioms": [], "note": "no module name for this declaration"}
        if h["source"] == "PaperLib":
            ok, out, _ = lake_build([mod], timeout=1800)
            if not ok: return {"status": "error", "axioms": [], "note": "lake build failed: " + out[-300:]}
        fn = "vd_ax_%08d.lean" % (abs(hash(key)) % 10**8)
        o, dt, to = run_lean(fn, f"import {mod}\n#print axioms {h['fullname']}\n", 600)
        try: os.remove(os.path.join(P, "AutoP", fn))
        except OSError: pass
        if "does not depend on any axioms" in o: res = classify([])
        else:
            m = re.search(r"depends on axioms: \[(.*?)\]", o, re.S)
            if not m: return {"status": "error", "axioms": [], "note": ("timeout " if to else "") + o[-300:]}
            res = classify([x.strip().rstrip("✝").strip() for x in m.group(1).split(",") if x.strip()])
        res["secs"] = round(time.time() - t, 1); res["checked"] = "kernel (#print axioms)"
    else:
        res = {"status": "unchecked", "axioms": [], "megatheorems": [], "other": [],
               "checked": f"not built here; source scan: {'proof is sorry' if h.get('sorry') else 'no sorry in this proof (dependencies unchecked)'}"}
        if h.get("sorry"): res["status"] = "sorry"; res["other"] = ["sorryAx (own proof)"]
    with _lock:
        c = _load(); c[key] = res; _save(c)
    return res
