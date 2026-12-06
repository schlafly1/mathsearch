"""Compile helpers for the PaperLib Lake project ($PAPERLIB_PROJ). Files are written to proj/AutoP/ and compiled with plain
`lean` using LEAN_PATH = proj packages (Mathlib fc4f59e == v4.36.0, TauCeti, cslib, PaperLib lazily fetched) + copilot Bench build
(so old bake-off goals' Bench.Pre.* modules import fine)."""
import os, re, subprocess, time, signal, json, threading, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PAPERLIB_HOME, PAPERLIB_PROJ, PL, C
P = PAPERLIB_PROJ
LEAN = os.path.expanduser("~/.elan/toolchains/leanprover--lean4---v4.36.0/bin/lean")
_lp = os.path.join(PAPERLIB_HOME, "leanpath.txt")
LP = open(_lp).read().strip() + ":" + os.path.join(C, "proj", ".lake", "build", "lib", "lean")
ENVB = dict(os.environ, PATH=os.path.expanduser("~/.elan/bin:") + os.environ["PATH"], LAKE_CONFIG=os.path.join(PAPERLIB_HOME, "lake-config.toml"),
            LAKE_CACHE_DIR=os.path.join(PAPERLIB_HOME, "lakecache"), LAKE_ARTIFACT_CACHE="true", RUST_MIN_STACK="8388608")
ENVL = dict(ENVB, LEAN_PATH=LP)
_blk = threading.Lock()
def run_lean(fname, text, timeout=300):
    os.makedirs(P + "AutoP", exist_ok=True); path = P + "AutoP/" + fname
    open(path, "w").write(text); t = time.time()
    pr = subprocess.Popen([LEAN, "AutoP/" + fname], cwd=P, env=ENVL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try: out, _ = pr.communicate(timeout=timeout); to = False
    except subprocess.TimeoutExpired:
        os.killpg(pr.pid, signal.SIGKILL); out, _ = pr.communicate(); out = (out or "") + "\n[TIMEOUT]"; to = True
    return out, round(time.time() - t, 1), to
def lake_build(targets, timeout=1800):
    """lake build (lazy-fetches PaperLib/TauCeti oleans from the public caches; compiles cslib/paper/AutoPre from source)."""
    with _blk:
        t = time.time()
        r = subprocess.run(["lake", "build", "-q"] + list(targets), cwd=P, env=ENVB, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stdout + r.stderr)[-4000:], round(time.time() - t, 1)
def module_exists(mod):
    return os.path.exists(P + mod.replace(".", "/") + ".lean")
