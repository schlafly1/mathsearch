#!/bin/bash
# resumable chain v2 (streaming chat w/ stall detection). safe to rerun.
cd "$(dirname "$0")"
for arm in LR LRX L; do python3 agent.py --model qwen3.6:35b --arm $arm --jobs 2 >> logs/run_qwen35_$arm.log 2>&1; done
python3 summarize.py > logs/summary_qwen.txt 2>&1; echo QWEN_DONE >> logs/summary_qwen.txt
for arm in L LRX LR; do python3 agent.py --model nemotron3:33b --arm $arm --jobs 2 >> logs/run_nemo33_$arm.log 2>&1; python3 summarize.py > logs/summary.txt 2>&1; done
echo PIPELINE_DONE >> logs/summary.txt
