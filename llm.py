"""Minimal Ollama client: streaming, inactivity timeout, retries, num_ctx always 32768 (the default 262k OOM-kills ollama)."""
import json, os, re, time, socket, urllib.request, urllib.error, http.client, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import OLL, JUDGE
STATS = {"calls": 0, "tokens": 0, "secs": 0.0}
def chat(msgs, think=False, npred=2048, timeout=600, model=None, temperature=0.2, fmt=None, idle=90):
    body = {"model": model or JUDGE, "messages": msgs, "stream": True, "think": think, "keep_alive": "30m",
            "options": {"num_ctx": 32768, "num_predict": npred, "temperature": temperature}}
    if fmt: body["format"] = fmt
    t0 = time.time(); err = None
    for attempt in range(4):
        if time.time() - t0 > timeout: break
        try:
            req = urllib.request.Request(OLL + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            r = urllib.request.urlopen(req, timeout=idle)
            content, thinking, n = "", "", 0
            for line in r:
                if time.time() - t0 > timeout: r.close(); raise socket.timeout("total timeout")
                if not line.strip(): continue
                d = json.loads(line); m = d.get("message", {})
                content += m.get("content", ""); thinking += m.get("thinking", "")
                if d.get("done"): n = d.get("eval_count", 0)
            STATS["calls"] += 1; STATS["tokens"] += n; STATS["secs"] += time.time() - t0
            return content, thinking
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:300]
            if "think" in msg and body.get("think"): body["think"] = False; continue
            err = RuntimeError(msg); time.sleep(5)
        except (urllib.error.URLError, ConnectionError, http.client.HTTPException, socket.timeout, TimeoutError, json.JSONDecodeError) as e:
            err = e; time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"LLM call failed: {err}")
def parse_json(s):
    s = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", s.strip())
    try: return json.loads(s)
    except Exception: pass
    for pat in (r"\{.*\}", r"\[.*\]"):
        m = re.search(pat, s, re.S)
        if m:
            try: return json.loads(m.group(0))
            except Exception: continue
    return None
def ask_json(msgs, **kw):
    for k in range(3):
        c, t = chat(msgs, fmt="json", **kw)
        j = parse_json(c) or parse_json(t)
        if j is not None: return j
    raise RuntimeError("no JSON from LLM: " + (c or t)[:300])
