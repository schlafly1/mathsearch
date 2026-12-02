#!/usr/bin/env python3
"""Optional: write one-sentence plain-English glosses for Lean declarations that have no docstring, using an Ollama
chat model (default llama3.1 via the same tunnel). Output: data/gloss.json (resumable). The gloss is indexed (FTS + embeddings)
and shown as 'gloss (LLM)' - it is a search aid, not a verified statement.
   python gloss.py [--limit N] [--workers 4]"""
import argparse, json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import corpus

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "gloss.json")
URL = os.environ.get("OLLAMA_URL", "http://localhost:11435"); MODEL = os.environ.get("GLOSS_MODEL", "llama3.1:latest")
PROMPT = ("Rewrite this Lean 4 declaration as ONE plain-English sentence a mathematician would use when searching for it. "
          "Use standard terminology (e.g. 'Euler totient', 'binomial coefficient', 'clique number', 'Hall's marriage theorem') only when the "
          "statement really is that. Describe exactly what it says; do not invent. No code, no preamble.\n\n"
          "Module: {title}\nName: {name}\nStatement: {statement}")

def key(it): return it["name"] + "@" + it["source_url"]

def gen(it):
    body = json.dumps({"model": MODEL, "prompt": PROMPT.format(**it), "stream": False,
                       "options": {"temperature": 0, "num_predict": 70}}).encode()
    req = urllib.request.Request(URL + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=300))["response"].strip().replace("\n", " ")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    done = json.load(open(OUT)) if os.path.exists(OUT) else {}
    todo = [i for i in corpus.all_items() if i["kind"].startswith("lean") and not i["doc"] and key(i) not in done]
    if a.limit: todo = todo[:a.limit]
    print(f"{len(todo)} to gloss ({len(done)} done)", flush=True)
    t0 = time.time(); n = 0
    def work(it):
        try: return key(it), gen(it)
        except Exception as e: return key(it), None
    with ThreadPoolExecutor(a.workers) as ex:
        for k, g in ex.map(work, todo):
            if g: done[k] = g
            n += 1
            if n % 25 == 0:
                json.dump(done, open(OUT, "w"), ensure_ascii=False); print(f"{n}/{len(todo)} {time.time()-t0:.0f}s", flush=True)
    json.dump(done, open(OUT, "w"), ensure_ascii=False); print("done", len(done), f"{time.time()-t0:.0f}s")
