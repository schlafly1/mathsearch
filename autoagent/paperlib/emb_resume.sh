#!/bin/bash
# resume module embeddings once qwen pipeline part is done (paused 10:41 PT because Spark chat calls were stalling)
cd "$(dirname "$0")"
until grep -q QWEN_DONE "$(dirname "$0")/../logs/summary_qwen.txt" 2>/dev/null; do sleep 60; done
python3 pl_emb.py mod >> logs/emb.log 2>&1
