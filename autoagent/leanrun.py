import os, re, subprocess, time, signal, json
from config import A, C, P
ENV = dict(os.environ, PATH=os.path.expanduser("~/.elan/bin:") + os.environ["PATH"])
def load(gid):
    for base in (A, C):
        path = os.path.join(base, "goals", gid + ".json")
        if os.path.exists(path):
            return json.load(open(path))
    raise FileNotFoundError("goal %s not found under %sgoals or %sgoals" % (gid, A, C))
def render(g, body, helpers="", extra=""):
    return f"import {g['pre_module']}\nimport Mathlib.Tactic.Common\n{extra}\n{helpers}\n\n{g['reopen']}\n\n{g['header']}\n{body}\n"
def run_lean(fname, text, timeout=300):
    path = P + "Bench/Auto/" + fname
    open(path, "w").write(text)
    t = time.time()
    pr = subprocess.Popen(["lake", "env", "lean", "Bench/Auto/" + fname], cwd=P, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try: out, _ = pr.communicate(timeout=timeout); to = False
    except subprocess.TimeoutExpired:
        os.killpg(pr.pid, signal.SIGKILL); out, _ = pr.communicate(); out = (out or "") + "\n[TIMEOUT]"; to = True
    return out, round(time.time() - t, 1), to

NOISE = re.compile(r"^(warning: \S+: repository has local changes:|  " + re.escape(os.path.abspath(P + ".lake/packages")) + r")")
def clean(out): return "\n".join(l for l in out.split("\n") if not NOISE.match(l))
