"""Goedel-Prover-V2 mode: whole-proof generation in the 'Complete the following Lean 4 code' format plus
compiler-error self-correction rounds. Not a tool-calling agent: retrieval results go in as a short comment block
(arms LR, LRX) and cross-repo imports are chosen and pasted by the harness (arm LRX).
  python3 agent_goedel.py --model goedel --arm L|LR|LRX [--jobs 2] [ids...]
Budget per goal: <=10 compiles (one per round), <=20 min model time (qwen runs: 10 min), num_predict 16384.
Harness import-check compiles (LRX, sorry proof) are not counted in the 10."""
import json, os, re, sys, time, argparse, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from leanrun import load, run_lean, A, C
import agent as AG
MAXC, MAXT = 10, 1200
NPRED = 6000
def force_code(model, msgs, thinking, timeout=300, npred=2500):
    """Thinking hit the cap / time: close the <think> block ourselves and make the model write the code (raw template)."""
    import urllib.request, socket
    hist = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in msgs)
    prompt = hist + "<|im_start|>assistant\n<think>\n" + thinking.strip() + "\n\nI have thought enough; now I will write the final Lean 4 proof.\n</think>\n\n```lean4\n"
    body = {"model": model, "prompt": prompt, "raw": True, "stream": True, "options": {"num_ctx": 32768, "num_predict": npred, "temperature": 0.3, "stop": ["<|im_end|>"]}}
    t0 = time.time(); out = ""
    r = urllib.request.urlopen(urllib.request.Request(AG.OLL + "/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=90)
    try:
        for line in r:
            if time.time() - t0 > timeout: break
            if not line.strip(): continue
            d = json.loads(line); out += d.get("response", "")
            if d.get("done") or "```" in out: break
    finally: r.close()
    return "```lean4\n" + out + ("" if out.rstrip().endswith("```") else "\n```")
def statement_block(g, imports_note, lemmas):
    ctx = g["prefix"][-3000:].replace("-/", "- /")
    s = "import Mathlib\n\n"
    s += "/- Context: end of the file before the theorem (all of it is available):\n" + ctx + "\n-/\n\n"
    if imports_note: s += imports_note + "\n"
    if lemmas: s += "-- Useful lemmas available in the environment (from search; not all relevant):\n" + "\n".join("-- " + l for l in lemmas) + "\n\n"
    s += g["reopen"] + "\n\n" + g["header"] + "\n  sorry\n"
    return s
PROMPT = """Complete the following Lean 4 code:

```lean4
{stmt}```

Before producing the Lean 4 code to formally prove the given theorem, provide a detailed proof plan outlining the main proof steps and strategies.
The plan should highlight key ideas, intermediate lemmas, and proof structures that will guide the construction of the final formal proof.
"""
FIX = """The proof (Round {k}) is not correct. Following is the compilation error message, where we use <error></error> to signal the position of the error.

{err}

Before producing the Lean 4 code to formally prove the given theorem, provide a detailed analysis of the error message.
"""
def split_code(code, g):
    """final ```lean4 block -> (helpers, proof). Statement stays the harness's fixed header."""
    short = g["name"].split(".")[-1]
    m = None
    for mm in re.finditer(r"(?m)^\s*(?:@\[[^\]]*\]\s*)?(?:theorem|lemma)\s+(?:[\w.']*\.)?" + re.escape(short) + r"(?![\w'])", code):
        m = mm
    if not m: return None, None
    before, after = code[:m.start()], code[m.start():]
    k = re.search(r":=\s*by\b", after)
    if not k: return None, None
    proof = after[k.end():]
    proof = re.split(r"(?m)^(?:end\b|theorem |lemma |#)", proof)[0]
    keep = []
    for l in before.split("\n"):
        if re.match(r"\s*(import|namespace|end\b|section|noncomputable section|variable|open\s|universe|set_option\s+\S+\s+\S+\s*$)", l): continue
        keep.append(l)
    helpers = "\n".join(keep).strip()
    helpers = re.sub(r"/-.*?-/", "", helpers, flags=re.S).strip()
    lines = [l for l in proof.split("\n")]
    while lines and not lines[0].strip(): lines.pop(0)
    if not lines: return helpers, None
    ind = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
    proof = "\n".join("  " + l[ind:] if l.strip() else "" for l in lines).rstrip()
    return helpers, proof
def mark_errors(text, diags, ranges):
    lines = text.split("\n"); errs = []
    for d in diags:
        if d["sev"] != "error": continue
        errs.append(f"{d['part']} line {d['line']}, col {d['col']}: {d['msg'][:1200]}")
    return "\n\n".join(errs)[:5000]
def harness_imports(g, R, gid_tag):
    """LRX: import top other-repo hits (helpers only if the hit itself uses the goal), keep those that compile with a sorry proof."""
    from importer import import_decl
    q = g["header"] + "\n" + json.load(open(A + f"cache/{g['id']}.json"))["goal_state"].split("⊢")[-1]
    hits = R.search(q, 8, lib=False)
    kept, notes, checks, tried = "", [], 0, set()
    for f, repo, path, line, stmt in hits:
        if checks >= 4 or kept.count("\n") > 300: break
        try: txt, msg = import_decl(repo, f, g["name"].split(".")[-1])
        except Exception as e: txt, msg = None, str(e)
        if not txt or txt in tried: continue
        tried.add(txt)
        cand = kept + "\n" + txt
        text, ranges = AG.build(g, cand, "", "  sorry")
        fname = f"{g['id']}_{gid_tag}_impchk{checks}.lean"; out, dt, to = run_lean(fname, text, 300); checks += 1
        diags, cout = AG.diagnose(out, fname, ranges)
        if not [d for d in diags if d["sev"] == "error"]:
            kept = cand; notes.append(msg)
    names = []
    for m in re.finditer(r"(?ms)^(?:theorem|lemma)\s+(\S+)(.*?):=", kept): names.append(m.group(1) + " " + " ".join(m.group(2).split())[:300])
    return kept, notes, checks, names
def solve(g, arm, model, outdir):
    from retrieval import Retriever, fmt
    R = Retriever(g, cross=(arm == "LRX")) if arm in ("LR", "LRX") else None
    cache = json.load(open(A + f"cache/{g['id']}.json"))
    lemmas, imports, impnote, impinfo = [], "", "", {}
    t0 = time.time()
    if R:
        q = g["header"] + "\n" + cache["goal_state"].split("⊢")[-1]
        lemmas = [f"{r[0]} {' '.join((r[4] or '').split())[:220]}" for r in R.search(q, 12)]
    tag = f"G{arm}"
    if arm == "LRX":
        imports, notes, checks, names = harness_imports(g, R, tag)
        impinfo = {"notes": notes, "check_compiles": checks, "imported_lines": imports.count("\n")}
        if names: impnote = "-- Lemmas imported from other Lean projects (already pasted earlier in this file, usable by name):\n" + "\n".join("-- " + n for n in names) + "\n"
    stmt = statement_block(g, impnote, lemmas)
    base = [{"role": "user", "content": PROMPT.format(stmt=stmt)}]
    msgs = list(base)
    log = {"id": g["id"], "arm": arm, "model": model, "mode": "goedel-wholeproof", "budget": {"compiles": MAXC, "model_secs": MAXT, "num_predict": NPRED},
           "imports_info": impinfo, "turns": [], "solved": False}
    ncomp, llm_secs, tokens = 0, 0.0, 0
    while ncomp < MAXC and MAXT - llm_secs > 30:
        tl = time.time(); sink = []; forced = False
        user_msg = msgs[-1]["content"] if len(msgs) == 1 else None
        cap = max(60, MAXT - llm_secs - 300)
        try: content, thinking, ntok, dr = AG.chat(model, msgs, timeout=cap, think=True, npred=NPRED, sink=sink)
        except Exception as e:
            part = (sink[1] + "\n" + sink[0]) if sink else ""
            content, thinking, ntok, dr = sink[0] if sink else "", sink[1] if sink else "", 0, "timeout-partial"
            if not sink:
                llm_secs += time.time() - tl
                log["turns"].append({"t": round(time.time() - t0, 1), "llm_error": str(e)[:300]}); break
        content = content if re.search(r"```lean", content) else ((thinking + "\n" + content) if re.search(r"```lean", thinking) else content)
        if not re.search(r"```lean4?\s*\n.*?:=\s*by", content, re.S) and thinking:
            # thinking ran out without an answer: force the code with a raw continuation
            try:
                content = force_code(model, msgs, thinking, timeout=max(60, MAXT - llm_secs - (time.time() - tl) + 120), npred=2500); forced = True
            except Exception as e2:
                content = content + "\n[force_code failed: %s]" % str(e2)[:100]
        llm_secs += time.time() - tl; tokens += ntok
        rec = {"t": round(time.time() - t0, 1), "tokens": ntok, "done": dr, "forced_answer": forced, "content_chars": len(content), "thinking_chars": len(thinking), "content_tail": content[-4000:]}
        log["turns"].append(rec)
        blocks = re.findall(r"```lean4?\s*\n(.*?)```", content, re.S)
        helpers, proof = (None, None)
        for b in reversed(blocks):
            helpers, proof = split_code(b, g)
            if proof: break
        if not proof:
            rec["parse_fail"] = True
            fb = "No complete Lean 4 code block with the theorem was found" + (" (output was cut off at the token limit)" if dr == "length" else "") + ". Give the complete Lean 4 code in a ```lean4 block."
            msgs = base + [{"role": "assistant", "content": content[-6000:]}, {"role": "user", "content": fb}]
            continue
        if AG.BANNED.search(proof + (helpers or "")):
            rec["rejected"] = True; err = "error: the proof uses sorry/admit/axiom/native_decide, which is not allowed."
        else:
            text, ranges = AG.build(g, imports, helpers or "", proof)
            fname = f"{g['id']}_{tag}_{ncomp}.lean"; out, dt, to = run_lean(fname, text, 300); ncomp += 1
            diags, cout = AG.diagnose(out, fname, ranges); v = AG.verdict(diags, cout, to, g, proof, helpers or "")
            rec.update(compile=ncomp, compile_secs=dt, verdict=v, file=fname, lean_out=cout[-6000:])
            if v["solved"]:
                log.update(solved=True, proof=proof, helpers=helpers, imports=imports, self_ref=v["self_ref"]); break
            err = mark_errors(text, diags, ranges) or AG.feedback(diags, cout, to)
            if v["sorry"] and not err: err = "declaration uses sorry"
            if R:
                for u in list(dict.fromkeys(AG.UNK.findall(cout)))[:3]:
                    hits = R.search(u.replace(".", " ").replace("_", " ") + " " + u, 5)
                    if hits: err += f"\n\n-- Lemmas resembling `{u}` that do exist:\n" + "\n".join("-- " + h for h in fmt(hits).split("\n"))
        prev = "```lean4\n" + (helpers + "\n\n" if helpers else "") + g["header"] + "\n" + proof + "\n```"
        msgs = base + [{"role": "assistant", "content": prev}, {"role": "user", "content": FIX.format(k=ncomp - 1, err=err)}]
        rec["feedback"] = err[:6000]
    log.update(compiles=ncomp, secs=round(time.time() - t0, 1), llm_secs=round(llm_secs, 1), tokens=tokens, n_turns=len(log["turns"]))
    json.dump(log, open(outdir + f"{g['id']}.json", "w"), indent=1)
    return log
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--arm", required=True)
    ap.add_argument("--jobs", type=int, default=2); ap.add_argument("--redo", action="store_true"); ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    outdir = A + f"runs/goedel32b/{a.arm}/"; os.makedirs(outdir, exist_ok=True)
    ids = a.ids or sorted(f[:-5] for f in os.listdir(C + "goals"))
    def bad(i):
        p = outdir + f"{i}.json"
        if not os.path.exists(p): return True
        d = json.load(open(p)); return (not d["solved"]) and any("llm_error" in t for t in d["turns"]) and d["compiles"] == 0
    todo = [i for i in ids if a.redo or bad(i)]
    def job(i):
        try:
            r = solve(load(i), a.arm, a.model, outdir)
            print(f"{time.strftime('%H:%M:%S')} goedel {a.arm} {i} solved={r['solved']} compiles={r['compiles']} secs={r['secs']} model={r['llm_secs']}", flush=True)
        except Exception:
            print(i, "CRASH", traceback.format_exc(), flush=True)
    with ThreadPoolExecutor(a.jobs) as ex: list(ex.map(job, todo))
if __name__ == "__main__": main()
