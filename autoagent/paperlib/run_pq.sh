#!/bin/bash
# P/Q goals: LR vs LRP concurrently (module-level semantic search disabled: module embeddings only partly built; BM25 + megatheorem embeddings used)
cd "$(dirname "$0")"
export PL_NO_MODEMB=1
NEW="P01 P02 P03 P04 P05 P06 P08 P09 P10 P12 P13 P14 P15 P16 Q01 Q02 Q03 Q04"
python3 agent_pl.py --model qwen3.6:35b --arm LR --jobs 1 $NEW >> logs/run_LR.log 2>&1 &
python3 agent_pl.py --model qwen3.6:35b --arm LRP --jobs 1 $NEW >> logs/run_LRP.log 2>&1 &
wait
python3 summarize_pl.py > logs/summary.txt 2>&1; echo "$(date +%T) ALL_DONE"
