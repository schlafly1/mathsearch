"""Fully automated Lean proof agent (no human in the loop).
  python3 agent.py --model qwen3.6:35b --arm L|LR|LRX [--jobs 2] [ids...]
Arms: L = model + compile loop; LR = + retrieval (BM25 + nomic embeddings over imported Mathlib, <search> tool,
auto-lookup of unknown identifiers); LRX = LR + other-repo lemmas in retrieval and an <import> tool.
Budget per goal: <=10 compiles, <=10 min of model time (compile time not counted), <=24 model turns. Logs: runs/<model>/<arm>/<id>.json"""
import json, os, re, sys, time, http.client, argparse, threading, urllib.request, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from leanrun import load, run_lean, clean, A, C
from config import OLL
MAXC, MAXT, MAXTURN = 10, 600, 24
OKAX = {"propext", "Classical.choice", "Quot.sound"}
BANNED = re.compile(r"\b(sorry|admit|axiom|implemented_by|extern|unsafe|skipKernelTC|native_decide|debug\.)\b")
SYS = """You are an automated theorem prover for Lean 4 (v4.36.0) with a current Mathlib (2026). Many Mathlib lemma names changed in 2024-2026 (e.g. snake_case/dot-notation renames), so do not trust old Lean 3 or early Lean 4 names. Lean 3 syntax (begin/end, `,` between tactics, `cases h with`) does not work.
You must prove the given theorem. The statement is fixed; you write only the tactic proof that goes after `:= by`.
Reply with exactly one action per message:
  <proof>
  tactic lines (indented 2 spaces)
  </proof>
Optionally put auxiliary lemmas you write yourself before the proof in <helpers> ... </helpers> (full Lean declarations; they are placed just before the theorem, inside the same namespace/variables).
{tools}Every <proof> is compiled; you will see the Lean errors. You have at most {maxc} compiles. `sorry`, `admit`, new axioms and native_decide are rejected. Tactics like exact?, apply?, simp?, aesop, grind, omega, nlinarith, positivity, fun_prop, norm_num, ring are available."""
TOOLS_R = """You may instead search for lemmas in the available Mathlib (free, does not use a compile):
  <search>keywords or a natural-language description</search>   (up to 3 per message)
"""
TOOLS_X = """You may also import a proved lemma from another Lean project listed in search results as [repo NAME: ...] (free, does not use a compile):
  <import>REPO FULL.LEMMA.NAME</import>
The lemma (and the lemmas it uses from that project) will be pasted before the theorem; then use it in your proof by its full name. If imported code fails to compile you can put <clear_imports/> in a message and paste a repaired copy in <helpers>.
"""
def chat(model, msgs, timeout, think=True, npred=6144, sink=None):
    """streamed chat: aborts if no data for 90 s (Ollama sometimes stalls) or total > timeout; retries stalls 3x"""
    import socket
    body = {"model": model, "messages": msgs, "stream": True, "think": think, "keep_alive": "30m",
            "options": {"num_ctx": 32768, "num_predict": npred, "temperature": 0.6}}
    t_start = time.time(); last_err = None
    for attempt in range(5):
        left = timeout - (time.time() - t_start)
        if left < 15: break
        try:
            req = urllib.request.Request(OLL + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            r = urllib.request.urlopen(req, timeout=90)
            content, thinking, ntok, dr = "", "", 0, None
            for line in r:
                if time.time() - t_start > timeout: r.close(); raise socket.timeout("total timeout")
                if not line.strip(): continue
                d = json.loads(line); m = d.get("message", {})
                content += m.get("content", ""); thinking += m.get("thinking", "")
                if sink is not None: sink[:] = [content, thinking]
                if d.get("done"): ntok = d.get("eval_count", 0); dr = d.get("done_reason")
            return content, thinking, ntok, dr
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:300]
            if "think" in msg and body.get("think"): body["think"] = False; continue
            raise RuntimeError(msg)
        except (urllib.error.URLError, ConnectionError, http.client.HTTPException, socket.timeout, TimeoutError) as e:
            last_err = e; time.sleep(5)
    raise RuntimeError(f"chat failed/stalled: {last_err}")
def tag(s, t): return [x.strip("\n") for x in re.findall(rf"<{t}>(.*?)</{t}>", s, re.S)]
def unfence(s):
    s = re.sub(r"^\s*```[a-z0-9]*\s*\n", "", s); s = re.sub(r"\n?\s*```\s*$", "", s); return s
def norm_proof(p, g):
    p = unfence(p)
    m = re.search(r":=\s*by\s*\n", p)
    if m and re.match(r"\s*(theorem|lemma|@\[|set_option)", p): p = p[m.end():]
    p = re.sub(r"^\s*by\s*\n", "", p)
    lines = p.split("\n"); ind = min([len(l) - len(l.lstrip()) for l in lines if l.strip()] or [0])
    return "\n".join("  " + l[ind:] if l.strip() else "" for l in lines)
def build(g, imports, helpers, proof):
    head = f"import {g['pre_module']}\nimport Mathlib.Tactic.Common\n\n"
    parts = [("import", head), ("imported", imports + "\n"), ("ctx", "\n" + g["reopen"] + "\n\n"), ("helpers", helpers + "\n\n"), ("stmt", g["header"] + "\n"), ("proof", proof + "\n"), ("check", f"\n#print axioms {g['name']}\n")]
    text, ranges, ln = "", [], 1
    for k, s in parts:
        n = s.count("\n"); ranges.append((k, ln, ln + n)); ln += n; text += s
    return text, ranges
def where(ranges, L):
    for k, a, b in ranges:
        if a <= L < b: return k, L - a + 1
    return "file", L
def diagnose(out, fname, ranges):
    out = clean(out); diags = []
    pat = re.compile(rf"^\S*{re.escape(fname)}:(\d+):(\d+): (error|warning|info)(?:\(\S+\))?: ?", re.M)
    ms = list(pat.finditer(out))
    for i, m in enumerate(ms):
        msg = out[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(out)].strip()
        k, rel = where(ranges, int(m.group(1)))
        diags.append({"sev": m.group(3), "part": k, "line": rel, "col": int(m.group(2)), "msg": msg})
    return diags, out
def verdict(diags, out, to, g, proof, helpers):
    errs = [d for d in diags if d["sev"] == "error"]
    sorry = any("declaration uses `sorry`" in d["msg"] or "declaration uses 'sorry'" in d["msg"] for d in diags)
    m = re.search(r"depends on axioms: \[(.*?)\]", out, re.S)
    axok = ("does not depend on any axioms" in out) or bool(m and set(x.strip() for x in m.group(1).split(",")) <= OKAX)
    self_ref = bool(re.search(r"(?<![\w.])" + re.escape(g["name"].split(".")[-1]) + r"(?![\w'])", proof))
    return {"errors": len(errs), "sorry": sorry, "axioms_ok": axok, "timeout": to, "self_ref": self_ref,
            "solved": not errs and not sorry and axok and not to and not BANNED.search(proof + helpers)}
def feedback(diags, out, to, maxchars=5000):
    if to: return "Compilation timed out (300 s). Use a faster proof."
    lines = []
    for d in diags:
        d = dict(d, msg=re.sub(r"\n?'[^'\n]*' (depends on axioms: \[.*?\]|does not depend on any axioms)", "", d["msg"], flags=re.S))
        if d["sev"] == "warning" and "declaration uses" not in d["msg"]: continue
        loc = {"proof": "proof line", "helpers": "helpers line", "imported": "imported code line"}.get(d["part"], d["part"] + " line")
        lines.append(f"{d['sev']} at {loc} {d['line']}, col {d['col']}:\n{d['msg'][:1500]}")
    if not lines: lines = ["(no diagnostics) raw output:\n" + out[-1500:]]
    s = "\n\n".join(lines); return s[:maxchars] + ("\n[... more errors truncated]" if len(s) > maxchars else "")
UNK = re.compile(r"(?:Unknown (?:identifier|constant)|unknown (?:identifier|constant)|Unknown name)\s*[`'‘]([^`'’]+)[`'’]")
def solve(g, arm, model, outdir):
    from retrieval import Retriever, fmt
    from importer import import_decl
    cache = json.load(open(A + f"cache/{g['id']}.json"))
    R = Retriever(g, cross=(arm == "LRX")) if arm in ("LR", "LRX") else None
    tools = (TOOLS_R if R else "") + (TOOLS_X if arm == "LRX" else "")
    sysmsg = SYS.format(tools=tools, maxc=MAXC)
    ctx = g["prefix"][-6000:]
    user = f"Context: the end of the file before the theorem (everything in it is available):\n```lean\n{ctx}\n```\n\nTheorem to prove (write only what follows `:= by`):\n```lean\n{g['header']}\n```\n\nInitial goal state:\n```\n{cache['goal_state']}\n```\n"
    if R:
        q = g["header"] + "\n" + cache["goal_state"].split("⊢")[-1]
        user += "\nPossibly useful Mathlib lemmas (from search; not all are relevant):\n" + fmt(R.search(q, 16)) + "\n"
        if arm == "LRX":
            user += "\nLemmas from other Lean projects (not in scope; use <import> to bring one in):\n" + fmt(R.search(q, 8, lib=False), other=True) + "\n"
    user += "\nGive your first action."
    msgs = [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}]
    log = {"id": g["id"], "arm": arm, "model": model, "turns": [], "solved": False, "compiles": 0}
    t0 = time.time(); imports = ""; ncomp = 0; tokens = 0; llm_secs = 0.0; consec = 0  # consec = consecutive non-compile turns (search/import)
    for turn in range(MAXTURN):
        left = MAXT - llm_secs
        if left < 20 or ncomp >= MAXC: break
        tl = time.time()
        try: content, thinking, ntok, dr = chat(model, msgs, timeout=min(left, 400)); llm_secs += time.time() - tl
        except Exception as e:
            log["turns"].append({"t": round(time.time() - t0, 1), "llm_error": str(e)[:300]}); break
        tokens += ntok
        if dr == "length" and not re.search(r"<(proof|search|import)>", content):
            # thinking hit the token cap: ask again without thinking, with a short summary of where it got to
            tl = time.time()
            try:
                c2, _, n2, dr = chat(model, msgs + [{"role": "user", "content": "Your previous attempt ran out of tokens while thinking. The last part of your reasoning was:\n" + thinking[-3000:] + "\nNow reply directly with one action."}], timeout=min(max(MAXT - llm_secs, 20), 200), think=False, npred=1500)
                llm_secs += time.time() - tl; tokens += n2; content = c2; dr = "length->nothink"
            except Exception as e: pass
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.S)
        rec = {"t": round(time.time() - t0, 1), "tokens": ntok, "done": dr, "content": content, "thinking_chars": len(thinking)}
        log["turns"].append(rec); msgs.append({"role": "assistant", "content": content})
        proofs, helpers, searches, imps = tag(content, "proof"), tag(content, "helpers"), tag(content, "search"), tag(content, "import")
        if "<clear_imports/>" in content: imports = ""
        if not proofs and "```" in content and not searches and not imps:
            blocks = re.findall(r"```[a-z0-9]*\s*\n(.*?)```", content, re.S)
            if blocks: proofs = [blocks[-1]]
        if proofs:
            consec = 0
            proof = norm_proof(proofs[-1], g); hel = unfence(helpers[-1]) if helpers else ""
            if BANNED.search(proof + hel):
                fb = "Rejected without compiling: sorry/admit/axiom/native_decide and similar are not allowed."
                rec["rejected"] = True
            else:
                text, ranges = build(g, imports, hel, proof)
                fname = f"{g['id']}_{arm}_{re.sub(r'[^A-Za-z0-9]', '', model)}_{ncomp}.lean"
                out, dt, to = run_lean(fname, text, 300); ncomp += 1
                diags, cout = diagnose(out, fname, ranges)
                v = verdict(diags, cout, to, g, proof, hel)
                rec.update({"compile": ncomp, "compile_secs": dt, "verdict": v, "file": fname, "lean_out": cout[-6000:]})
                if v["solved"]:
                    log.update(solved=True, proof=proof, helpers=hel, imports=imports, self_ref=v["self_ref"]); break
                fb = feedback(diags, cout, to)
                if R:
                    unk = list(dict.fromkeys(UNK.findall(cout)))[:3]
                    for u in unk:
                        hits = R.search(u.replace(".", " ").replace("_", " ") + " " + u, 5)
                        if hits: fb += f"\n\nLemmas whose names/statements resemble `{u}`:\n" + fmt(hits)
                fb = f"Compile {ncomp}/{MAXC} failed.\n" + fb + "\n\nFix the proof and give your next action."
        elif (searches or imps) and R and consec >= 2:
            fb = "Search/import limit reached: you have used 2 consecutive turns on lookups. You must now submit a <proof> (your best attempt using what you have found); its compile errors will guide you."; rec["forced_proof"] = True
        elif searches and R:
            consec += 1; fb = ""
            for s in searches[:3]:
                fb += f"Search results for '{s[:200]}':\n" + (fmt(R.search(s, 10)) or "(none)") + "\n"
                if arm == "LRX": fb += "Other projects:\n" + (fmt(R.search(s, 4, lib=False), other=True) or "(none)") + "\n"
            fb += "\nGive your next action."
        elif imps and arm == "LRX":
            consec += 1; fb = ""
            for im in imps[:2]:
                from importer import resolve_import
                rr = resolve_import(im, g["name"].split(".")[-1])
                if rr[0] is None: fb += f"Bad import '{im}': {rr[1]}\n"; continue
                try: txt, msg = import_decl(rr[0], rr[1], g["name"].split(".")[-1])
                except Exception as e: txt, msg = None, f"import failed: {e}"
                if txt: imports += "\n" + txt; fb += msg + f"\nImported code ({txt.count(chr(10))} lines):\n```lean\n{txt[:6000]}\n```\n"
                else: fb += msg + "\n"
                rec.setdefault("imports", []).append(msg)
            fb += "\nGive your next action."
        else:
            fb = "I could not find an action. Reply with <proof>...</proof>" + (", <search>...</search>" if R else "") + (" or <import>REPO NAME</import>" if arm == "LRX" else "") + "."
            if dr == "length": fb = "Your reply was cut off (token limit). Think less and reply with an action."
        msgs.append({"role": "user", "content": fb}); rec["feedback"] = fb[:8000]
        # keep the context small: elide old feedback beyond the last 4 exchanges
        for m in msgs[2:-8]:
            if m["role"] == "user" and not m["content"].startswith("[elided"): m["content"] = "[elided old feedback]"
    log.update(compiles=ncomp, secs=round(time.time() - t0, 1), llm_secs=round(llm_secs, 1), tokens=tokens, n_turns=len(log["turns"]))
    json.dump(log, open(outdir + f"{g['id']}.json", "w"), indent=1)
    return log
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--arm", required=True)
    ap.add_argument("--jobs", type=int, default=2); ap.add_argument("--redo", action="store_true"); ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    outdir = A + f"runs/{re.sub(r'[^A-Za-z0-9.]', '_', a.model)}/{a.arm}/"; os.makedirs(outdir, exist_ok=True)
    ids = a.ids or sorted(f[:-5] for f in os.listdir(C + "goals"))
    def bad(i):
        p = outdir + f"{i}.json"
        if not os.path.exists(p): return True
        d = json.load(open(p)); return (not d["solved"]) and any("llm_error" in t for t in d["turns"]) and d["compiles"] == 0
    todo = [i for i in ids if a.redo or bad(i)]
    def job(i):
        try:
            r = solve(load(i), a.arm, a.model, outdir)
            print(f"{time.strftime('%H:%M:%S')} {a.model} {a.arm} {i} solved={r['solved']} compiles={r['compiles']} secs={r['secs']}", flush=True)
        except Exception:
            print(i, "CRASH", traceback.format_exc(), flush=True)
    with ThreadPoolExecutor(a.jobs) as ex: list(ex.map(job, todo))
if __name__ == "__main__": main()
