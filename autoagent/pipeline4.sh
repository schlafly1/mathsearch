#!/bin/bash
# Goedel plan v2: LRX on all 26, then L on LRX-solved + 5 others (see pick_L.py), LR only if time (not run by default)
cd "$(dirname "$0")"
M="hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M"
python3 agent_goedel.py --model "$M" --arm LRX --jobs 2 >> logs/run_goedel_LRX.log 2>&1
python3 agent_goedel.py --model "$M" --arm LRX --jobs 2 >> logs/run_goedel_LRX.log 2>&1   # retry crashed goals
python3 pick_L.py > logs/goedel_L_ids.txt
python3 agent_goedel.py --model "$M" --arm L --jobs 2 $(cat logs/goedel_L_ids.txt) >> logs/run_goedel_L.log 2>&1
python3 summarize.py > logs/summary.txt 2>&1
echo GOEDEL_DONE >> logs/summary.txt
