#!/bin/bash
# after qwen LRX finishes: rerun goals that died on LLM stalls (streaming chat with stall detection), then summarize
cd "$(dirname "$0")"
while [ ! -f logs/run_qwen35_LRX.log ] || pgrep -f "agent.py --model qwen3.6:35b --arm LRX" >/dev/null; do sleep 30; done
for arm in L LR LRX; do python3 agent.py --model qwen3.6:35b --arm $arm --jobs 2 >> logs/run_qwen35_$arm.log 2>&1; done
python3 summarize.py > logs/summary_qwen.txt 2>&1
echo FOLLOWUP_DONE >> logs/summary_qwen.txt
