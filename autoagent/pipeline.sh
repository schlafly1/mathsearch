#!/bin/bash
# resumable chain; safe to rerun
cd "$(dirname "$0")"
while pgrep -f "agent.py --model qwen3.6:35b --arm L " >/dev/null; do sleep 30; done
python3 agent.py --model qwen3.6:35b --arm L --jobs 2 >> logs/run_qwen35_L.log 2>&1
while pgrep -f emb_build.py >/dev/null; do sleep 30; done
python3 emb_build.py >> logs/emb_build.log 2>&1   # no-op if complete
for arm in LR LRX; do python3 agent.py --model qwen3.6:35b --arm $arm --jobs 2 >> logs/run_qwen35_$arm.log 2>&1; done
python3 summarize.py > logs/summary.txt 2>&1
for arm in L LRX LR; do python3 agent.py --model nemotron3:33b --arm $arm --jobs 2 >> logs/run_nemo33_$arm.log 2>&1; python3 summarize.py > logs/summary.txt 2>&1; done
echo PIPELINE_DONE >> logs/summary.txt
