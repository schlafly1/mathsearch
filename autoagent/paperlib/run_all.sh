#!/bin/bash
# PaperLib experiment chain (nohup). Waits for the qwen part of autoagent/pipeline2.sh to finish (QWEN_DONE), so qwen slots on Spark are free.
cd "$(dirname "$0")"
AA="$(cd "$(dirname "$0")/.." && pwd)"
until grep -q QWEN_DONE "$AA/logs/summary_qwen.txt" 2>/dev/null; do sleep 60; done
echo "$(date +%T) QWEN_DONE seen; starting LRXP on bake-off goals that failed in qwen LRX"
OLD=$(python3 -c "
import json,glob,os
print(' '.join(sorted(os.path.basename(f)[:-5] for f in glob.glob('$AA/runs/qwen3.6_35b/LRX/*.json') if not json.load(open(f))['solved'])))")
echo "old failed: $OLD"
python3 agent_pl.py --model qwen3.6:35b --arm LRXP --jobs 2 $OLD >> logs/run_LRXP.log 2>&1
until grep -q "^done" <(grep -A100000 "^mod " logs/emb.log); do sleep 60; done
NEW="P01 P02 P03 P04 P05 P06 P08 P09 P10 P12 P13 P14 P15 P16 Q01 Q02 Q03 Q04"
echo "$(date +%T) starting LR and LRP on $NEW"
python3 agent_pl.py --model qwen3.6:35b --arm LR --jobs 1 $NEW >> logs/run_LR.log 2>&1 &
python3 agent_pl.py --model qwen3.6:35b --arm LRP --jobs 1 $NEW >> logs/run_LRP.log 2>&1 &
wait
python3 summarize_pl.py > logs/summary.txt 2>&1
echo "$(date +%T) ALL_DONE"
