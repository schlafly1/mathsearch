"""PaperLib arms for the automated Lean agent (separate from autoagent/agent.py, which a running pipeline uses).
  python3 agent_pl.py --model qwen3.6:35b --arm LR|LRP|LRXP [--jobs 2] [ids...]
Goals: P*/Q* from paperlib/goals (paper / PaperLib-megatheorem goals), M*/R*/X* from copilot/goals (bake-off).
Arms: LR = model + compile loop + Mathlib retrieval; LRP = LR + PaperLib search + <import>PaperLib NAME</import> (adds `import MODULE`,
lazily fetching prebuilt oleans); LRXP = LRX (other-repo source import) + PaperLib. Same budget as agent.py.
Every compile ends with `#print axioms`; non-standard axioms are classified: *.megatheoremAx -> 'solved_with_axioms', other -> fail.
Imported PaperLib lemmas get an immediate `#print axioms` check whose result is shown to the model."""
import json, os, re, sys, time, argparse, threading, traceback, sqlite3
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
import agent as AG
from agent import chat, tag, unfence, norm_proof, diagnose, feedback, UNK, BANNED, OKAX, SYS, TOOLS_R, TOOLS_X, MAXC, MAXT, MAXTURN
from retrieval import Retriever, fmt, DECLS, FTS
from importer import import_decl
from pl_lean import run_lean, lake_build, PL
from plretrieval import PaperLibSearch, fmt_pl, pl_conn
import retrieval as _R, plretrieval as _PR, numpy as _np
_orig_eq = _R.embed_query
def _safe_eq(q):
    """embedding with retries; on repeated failure fall back to a zero vector (-> BM25-only for this query) instead of crashing the goal"""
    for i in range(4):
        try: return _orig_eq(q)
        except Exception: time.sleep(10)
    return _np.zeros(768, _np.float32)
_R.embed_query = _safe_eq; _PR.embed_query = _safe_eq
from config import A, C, PL as _PL
PL = _PL
TOOLS_P = """You may also search PaperLib, a very large AI-generated Lean library of formalized research mathematics built on Mathlib (results tagged [PaperLib: MODULE]; your <search> queries cover it too). Lemmas marked (in scope) can be used directly by full name. To use any other PaperLib lemma:
  <import>PaperLib FULL.LEMMA.NAME</import>
which adds `import MODULE` at the top of the file (free, does not use a compile) and shows the lemma's axioms. PaperLib statements can contain mistakes; declarations marked megatheorem are UNPROVED (backed by an axiom): a proof that depends on one only counts as conditional, so prefer axiom-free routes when they exist.
"""
def load_goal(gid):
    if gid[0] in "PQ":
        return json.load(open(PL + f"goals/{gid}.json")), PL + f"cache/{gid}"
    for base in (A, C):
        path = os.path.join(base, "goals", gid + ".json")
        if os.path.exists(path):
            return json.load(open(path)), A + f"cache/{gid}"
    raise FileNotFoundError("goal %s not found" % gid)
class MRetriever(Retriever):
    """Mathlib retriever reading the module list from an arbitrary cache path (paper goals keep their caches under paperlib/)."""
    def __init__(self, g, mods_path, cross=False):
        self.g, self.cross, self.use_emb = g, cross, True
        self.mods = set(open(mods_path).read().split("\n")); self.short = g["name"].split(".")[-1]
        self.file = g["file"]; self.line = int(g.get("line") or 0)
        self.db = sqlite3.connect(DECLS, check_same_thread=False); self.fts = sqlite3.connect(FTS, check_same_thread=False); self.seen = set()
_imp_lock = threading.Lock(); _imp = None
def importers_of(module):
    """all PaperLib modules that (transitively) import `module` (forbidden for PaperLib-internal goals: they contain the target)."""
    global _imp
    with _imp_lock:
        if _imp is None:
            _imp = {}
            for m, d in pl_conn().execute("select module, dep from imp where dep like 'PaperLib.%'"): _imp.setdefault(d, set()).add(m)
    seen, todo = {module}, [module]
    while todo:
        for x in _imp.get(todo.pop(), ()):
            if x not in seen: seen.add(x); todo.append(x)
    return seen
def classify_axioms(out):
    m = re.search(r"depends on axioms: \[(.*?)\]", out, re.S)
    if not m: return [], []
    axs = [x.strip().rstrip("✝").strip() for x in m.group(1).split(",") if x.strip()]
    extra = [a for a in axs if a not in OKAX]
    return [a for a in extra if a.endswith("megatheoremAx")], [a for a in extra if not a.endswith("megatheoremAx")]
def build(g, pl_imports, src_imports, helpers, proof):
    head = f"import {g['pre_module']}\nimport Mathlib.Tactic.Common\n" + "".join(f"import {m}\n" for m in pl_imports) + "\n"
    parts = [("import", head), ("imported", src_imports + "\n"), ("ctx", "\n" + g["reopen"] + "\n\n"), ("helpers", helpers + "\n\n"),
             ("stmt", g["header"] + "\n"), ("proof", proof + "\n"), ("check", f"\n#print axioms {g['name']}\n")]
    text, ranges, ln = "", [], 1
    for k, s in parts:
        n = s.count("\n"); ranges.append((k, ln, ln + n)); ln += n; text += s
    return text, ranges
def verdict(diags, out, to, g, proof, helpers):
    errs = [d for d in diags if d["sev"] == "error"]
    sorry = any("declaration uses `sorry`" in d["msg"] or "declaration uses 'sorry'" in d["msg"] for d in diags)
    has_ax = ("does not depend on any axioms" in out) or ("depends on axioms" in out)
    mega, other = classify_axioms(out)
    self_ref = bool(re.search(r"(?<![\w.])" + re.escape(g["name"].split(".")[-1]) + r"(?![\w'])", proof))
    base = not errs and not sorry and not to and has_ax and not BANNED.search(proof + helpers) and not other
    return {"errors": len(errs), "sorry": sorry, "timeout": to, "self_ref": self_ref, "mega_axioms": mega, "other_axioms": other,
            "solved": base and not mega, "solved_with_axioms": base and bool(mega)}
class PLTool:
    def __init__(self, g, mods):
        self.g = g; self.mods = mods
        forbid_mods = set()
        if g["id"].startswith("Q"): forbid_mods = importers_of(g["pl_module"])
        self.forbid_mods = forbid_mods
        exn = {g.get("pl_fullname", "")}
        self.S = PaperLibSearch(short=None if g["id"].startswith("Q") else g["name"].split(".")[-1], exclude_names=exn, exclude_modules=forbid_mods)
        self.db = pl_conn()
    def fmt(self, rows, imported=()):
        s = fmt_pl(rows); out = []
        for line, r in zip(s.split("\n"), rows):
            out.append(line.replace("[PaperLib:", "(in scope) [PaperLib:") if (r[1] in self.mods or r[1] in imported) else line)
        return "\n".join(out)
    def resolve(self, name):
        r = self.db.execute("select fullname, module, kind, mega, mega_cor, stmt from decl where fullname=? and private=0", (name,)).fetchone()
        if not r:
            short = name.split(".")[-1]
            cs = [x for x in self.db.execute("select fullname, module, kind, mega, mega_cor, stmt from decl where name=? and private=0", (short,)) if x[0].endswith(name)]
            r = cs[0] if cs else None
        return r
    def do_import(self, name, imported):
        r = self.resolve(name)
        if not r: return None, f"PaperLib has no public declaration named {name}."
        full, mod = r[0], r[1]
        if full == self.g.get("pl_fullname") or mod in self.forbid_mods or (not self.g["id"].startswith("Q") and full.split(".")[-1] == self.g["name"].split(".")[-1]):
            return None, f"refusing to import {full}: it is (or depends on) the goal itself."
        if mod in self.mods or mod in imported: return None, f"{full} is already in scope (module {mod} is imported); use it directly."
        ok, out, dt = lake_build([mod], timeout=1200)
        if not ok: return None, f"could not build/fetch {mod}: {out[-600:]}"
        o2, _, _ = run_lean(f"{self.g['id']}_axchk_{abs(hash(full)) % 10**8}.lean", f"import {mod}\n#check @{full}\n#print axioms {full}\n", 300)
        mega, other = classify_axioms(o2)
        axmsg = ("axioms: standard only (propext, Classical.choice, Quot.sound)" if not mega and not other else
                 "WARNING axioms: " + ", ".join(mega + other) + (" (megatheorem = unproved literature result; proofs using it are conditional)" if mega else ""))
        return mod, f"imported {full} (adds `import {mod}`; {axmsg}).\nStatement: {' '.join((r[5] or '').split())[:600]}", {"name": full, "module": mod, "mega": mega, "other": other, "fetch_secs": dt}
def solve(g, cpath, arm, model, outdir):
    cache = json.load(open(cpath + ".json"))
    use_x = arm == "LRXP"; use_p = arm in ("LRP", "LRXP")
    R = MRetriever(g, cpath + ".mods", cross=use_x)
    mods = R.mods
    P = PLTool(g, mods) if use_p else None
    tools = TOOLS_R + (TOOLS_X if use_x else "") + (TOOLS_P if use_p else "")
    sysmsg = SYS.format(tools=tools, maxc=MAXC)
    ctx = g["prefix"][-6000:]
    user = f"Context: the end of the file before the theorem (everything in it is available):\n```lean\n{ctx}\n```\n\nTheorem to prove (write only what follows `:= by`):\n```lean\n{g['header']}\n```\n\nInitial goal state:\n```\n{cache['goal_state']}\n```\n"
    q = g["header"] + "\n" + cache["goal_state"].split("⊢")[-1]
    user += "\nPossibly useful Mathlib lemmas (from search; not all are relevant):\n" + fmt(R.search(q, 16)) + "\n"
    if use_x: user += "\nLemmas from other Lean projects (not in scope; use <import> to bring one in):\n" + fmt(R.search(q, 8, lib=False), other=True) + "\n"
    if use_p: user += "\nPossibly useful PaperLib declarations (from search):\n" + P.fmt(P.S.search(q, 8)) + "\n"
    user += "\nGive your first action."
    msgs = [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}]
    log = {"id": g["id"], "arm": arm, "model": model, "turns": [], "solved": False, "solved_with_axioms": False, "compiles": 0, "pl_imports": []}
    t0 = time.time(); src_imports = ""; pl_imports = []; ncomp = 0; tokens = 0; llm_secs = 0.0; consec = 0
    for turn in range(MAXTURN):
        left = MAXT - llm_secs
        if left < 20 or ncomp >= MAXC: break
        tl = time.time()
        try: content, thinking, ntok, dr = chat(model, msgs, timeout=min(left, 400)); llm_secs += time.time() - tl
        except Exception as e:
            log["turns"].append({"t": round(time.time() - t0, 1), "llm_error": str(e)[:300]}); break
        tokens += ntok
        if dr == "length" and not re.search(r"<(proof|search|import)>", content):
            tl = time.time()
            try:
                c2, _, n2, dr = chat(model, msgs + [{"role": "user", "content": "Your previous attempt ran out of tokens while thinking. The last part of your reasoning was:\n" + thinking[-3000:] + "\nNow reply directly with one action."}], timeout=min(max(MAXT - llm_secs, 20), 200), think=False, npred=1500)
                llm_secs += time.time() - tl; tokens += n2; content = c2; dr = "length->nothink"
            except Exception: pass
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.S)
        rec = {"t": round(time.time() - t0, 1), "tokens": ntok, "done": dr, "content": content, "thinking_chars": len(thinking)}
        log["turns"].append(rec); msgs.append({"role": "assistant", "content": content})
        proofs, helpers, searches, imps = tag(content, "proof"), tag(content, "helpers"), tag(content, "search"), tag(content, "import")
        if "<clear_imports/>" in content: src_imports = ""
        if not proofs and "```" in content and not searches and not imps:
            blocks = re.findall(r"```[a-z0-9]*\s*\n(.*?)```", content, re.S)
            if blocks: proofs = [blocks[-1]]
        if proofs:
            consec = 0
            proof = norm_proof(proofs[-1], g); hel = unfence(helpers[-1]) if helpers else ""
            if BANNED.search(proof + hel):
                fb = "Rejected without compiling: sorry/admit/axiom/native_decide and similar are not allowed."; rec["rejected"] = True
            else:
                text, ranges = build(g, pl_imports, src_imports, hel, proof)
                fname = f"{g['id']}_{arm}_{re.sub(r'[^A-Za-z0-9]', '', model)}_{ncomp}.lean"
                out, dt, to = run_lean(fname, text, 300); ncomp += 1
                diags, cout = diagnose(out, fname, ranges)
                v = verdict(diags, cout, to, g, proof, hel)
                rec.update({"compile": ncomp, "compile_secs": dt, "verdict": v, "file": fname, "lean_out": cout[-6000:]})
                if v["solved"] or v["solved_with_axioms"]:
                    log.update(solved=v["solved"], solved_with_axioms=v["solved_with_axioms"], mega_axioms=v["mega_axioms"], proof=proof, helpers=hel,
                               imports=src_imports, pl_import_lines=pl_imports, self_ref=v["self_ref"]); break
                fb = feedback(diags, cout, to)
                if v["other_axioms"]: fb += "\nNon-standard axioms used: " + ", ".join(v["other_axioms"])
                unk = list(dict.fromkeys(UNK.findall(cout)))[:3]
                for u in unk:
                    hits = R.search(u.replace(".", " ").replace("_", " ") + " " + u, 5)
                    if hits: fb += f"\n\nLemmas whose names/statements resemble `{u}`:\n" + fmt(hits)
                    if P:
                        ph = P.S.search(u.replace(".", " ").replace("_", " ") + " " + u, 3)
                        if ph: fb += "\nPaperLib:\n" + P.fmt(ph, pl_imports)
                fb = f"Compile {ncomp}/{MAXC} failed.\n" + fb + "\n\nFix the proof and give your next action."
        elif (searches or imps) and consec >= 2:
            fb = "Search/import limit reached: you have used 2 consecutive turns on lookups. You must now submit a <proof> (your best attempt using what you have found); its compile errors will guide you."; rec["forced_proof"] = True
        elif searches:
            consec += 1; fb = ""
            for s in searches[:3]:
                fb += f"Search results for '{s[:200]}':\n" + (fmt(R.search(s, 10)) or "(none)") + "\n"
                if use_x: fb += "Other projects:\n" + (fmt(R.search(s, 4, lib=False), other=True) or "(none)") + "\n"
                if use_p: fb += "PaperLib:\n" + (P.fmt(P.S.search(s, 6), pl_imports) or "(none)") + "\n"
            fb += "\nGive your next action."
        elif imps and (use_x or use_p):
            consec += 1; fb = ""
            for im in imps[:2]:
                p = im.split()
                if len(p) < 2: fb += f"Bad import '{im}': use <import>REPO FULL.NAME</import>\n"; continue
                if p[0].lower() == "paperlib" and use_p:
                    try: res = P.do_import(p[1], pl_imports)
                    except Exception as e: res = (None, f"import failed: {e}")
                    if res[0]:
                        if res[0] not in pl_imports: pl_imports.append(res[0])
                        log["pl_imports"].append(res[2])
                    fb += res[1] + "\n"; rec.setdefault("imports", []).append(res[1][:300])
                elif use_x:
                    try: txt, msg = import_decl(p[0], p[1], g["name"].split(".")[-1])
                    except Exception as e: txt, msg = None, f"import failed: {e}"
                    if txt: src_imports += "\n" + txt; fb += msg + f"\nImported code ({txt.count(chr(10))} lines):\n```lean\n{txt[:6000]}\n```\n"
                    else: fb += msg + "\n"
                    rec.setdefault("imports", []).append(msg)
                else: fb += f"Only PaperLib imports are available: <import>PaperLib FULL.NAME</import>\n"
            fb += "\nGive your next action."
        else:
            fb = "I could not find an action. Reply with <proof>...</proof>, <search>...</search>" + (" or <import>REPO NAME</import>" if (use_x or use_p) else "") + "."
            if dr == "length": fb = "Your reply was cut off (token limit). Think less and reply with an action."
        msgs.append({"role": "user", "content": fb}); rec["feedback"] = fb[:8000]
        for m in msgs[2:-8]:
            if m["role"] == "user" and not m["content"].startswith("[elided"): m["content"] = "[elided old feedback]"
    log.update(compiles=ncomp, secs=round(time.time() - t0, 1), llm_secs=round(llm_secs, 1), tokens=tokens, n_turns=len(log["turns"]))
    json.dump(log, open(outdir + f"{g['id']}.json", "w"), indent=1)
    return log
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", required=True); ap.add_argument("--arm", required=True)
    ap.add_argument("--jobs", type=int, default=2); ap.add_argument("--redo", action="store_true"); ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    outdir = PL + f"runs/{re.sub(r'[^A-Za-z0-9.]', '_', a.model)}/{a.arm}/"; os.makedirs(outdir, exist_ok=True)
    def bad(i):
        p = outdir + f"{i}.json"
        if not os.path.exists(p): return True
        d = json.load(open(p)); return (not d["solved"]) and any("llm_error" in t for t in d["turns"]) and d["compiles"] == 0
    todo = [i for i in a.ids if a.redo or bad(i)]
    def job(i):
        try:
            g, cpath = load_goal(i); r = solve(g, cpath, a.arm, a.model, outdir)
            print(f"{time.strftime('%H:%M:%S')} {a.model} {a.arm} {i} solved={r['solved']} with_axioms={r['solved_with_axioms']} compiles={r['compiles']} secs={r['secs']} pl_imports={[x['name'] for x in r['pl_imports']]}", flush=True)
        except Exception:
            print(i, "CRASH", traceback.format_exc(), flush=True)
    with ThreadPoolExecutor(a.jobs) as ex: list(ex.map(job, todo))
if __name__ == "__main__": main()
