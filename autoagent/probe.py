import json, time, urllib.request, sys
from config import OLL as U
def chat(model, msg, think=None, n=400, timeout=600):
    body={"model":model,"messages":[{"role":"user","content":msg}],"stream":False,"options":{"num_predict":n,"temperature":0.2,"num_ctx":32768},"keep_alive":"0"}
    if think is not None: body["think"]=think
    r=urllib.request.Request(U+"/api/chat",json.dumps(body).encode(),{"Content-Type":"application/json"})
    t=time.time(); d=json.load(urllib.request.urlopen(r,timeout=timeout)); return d, time.time()-t
models=sys.argv[1:]
P="Give a Lean 4 (Mathlib) proof. Reply with only the tactic block.\ntheorem t (a b : ℕ) (h : a ≤ b) : a * a ≤ b * b := by"
for m in models:
    try:
        d,dt=chat(m,P,think=False)
        ec=d.get("eval_count",0); ed=d.get("eval_duration",1)/1e9; ld=d.get("load_duration",0)/1e9
        print(json.dumps({"model":m,"ok":True,"wall":round(dt,1),"load_s":round(ld,1),"tok":ec,"tok_s":round(ec/ed,1) if ed else None,"out":d["message"]["content"][:200]}),flush=True)
    except Exception as e:
        print(json.dumps({"model":m,"ok":False,"err":str(e)[:300]}),flush=True)
