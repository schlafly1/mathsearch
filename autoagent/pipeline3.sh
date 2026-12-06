#!/bin/bash
# Goedel runs. waits for the pull to finish, smoke-tests, then L -> LR -> LRX (resumable).
cd "$(dirname "$0")"
OLL="${OLLAMA_HOST:-${OLLAMA_URL:-http://127.0.0.1:11434}}"
case "$OLL" in http://*|https://*) ;; *) OLL="http://$OLL" ;; esac
M="hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M"
until curl -s "$OLL/api/tags" | grep -q "Goedel-Prover-V2-32B-GGUF"; do sleep 60; done
python3 - <<PY >> logs/goedel_smoke.txt 2>&1
import json,time,urllib.request
b={"model":"$M","messages":[{"role":"user","content":"Complete the following Lean 4 code:\n\n\`\`\`lean4\nimport Mathlib\n\ntheorem t (a b : ℕ) (h : a ≤ b) : a * a ≤ b * b := by\n  sorry\n\`\`\`\n"}],"stream":False,"options":{"num_ctx":32768,"num_predict":4000,"temperature":0.6}}
t=time.time();d=json.load(urllib.request.urlopen(urllib.request.Request("$OLL/api/chat",json.dumps(b).encode(),{"Content-Type":"application/json"}),timeout=900))
print(json.dumps({"wall":round(time.time()-t,1),"load_s":round(d.get("load_duration",0)/1e9,1),"tok":d.get("eval_count"),"tok_s":round(d.get("eval_count",0)/(d.get("eval_duration",1)/1e9),1),"out_tail":d["message"]["content"][-800:]}))
PY
for arm in LRX L LR; do python3 agent_goedel.py --model "$M" --arm $arm --jobs 2 >> logs/run_goedel_$arm.log 2>&1; python3 summarize.py > logs/summary.txt 2>&1; done
echo GOEDEL_DONE >> logs/summary.txt
