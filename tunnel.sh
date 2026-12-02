#!/bin/sh
# Forward localhost:11435 -> Ollama on spark (via the existing ~/.ssh/config host "spark", jump through cyber1).
# Nothing is installed on the remote machine; the tunnel only forwards to its already-running Ollama.
pgrep -f "11435:localhost:11434 spark" >/dev/null || ssh -f -N -o BatchMode=yes -o ExitOnForwardFailure=yes -L 11435:localhost:11434 spark
curl -s -m 5 localhost:11435/api/tags >/dev/null && echo "ollama tunnel OK (localhost:11435)" || echo "tunnel FAILED"
