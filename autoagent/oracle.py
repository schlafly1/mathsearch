import sys, os, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import *
from concurrent.futures import ThreadPoolExecutor
def f(gid):
    g=load(gid); pr=norm_proof(g['orig_proof'], g); text,ranges=build(g,"","",pr); fn=f"{gid}_oracle.lean"
    out,dt,to=run_lean(fn,text,300); d,co=diagnose(out,fn,ranges); return gid, dt, verdict(d,co,to,g,pr,"")['solved']
_gdir = A+"goals" if os.path.isdir(A+"goals") else C+"goals"
ids=sorted(x[:-5] for x in os.listdir(_gdir) if x.endswith(".json"))
with ThreadPoolExecutor(3) as ex:
    for r in ex.map(f, ids): print(*r)
