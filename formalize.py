"""Claim -> Lean formalization step for the verdict tool (`verdict.py --formalize`).

  1. translate: qwen writes 1-3 candidate Lean 4 propositions for the claim (faithful, never corrected), compile-and-fix loop
     (`lean` on `theorem _ : P := by sorry` against Mathlib, plus PaperLib modules the translator asks for);
     a blind back-translation to English and a strict claim-vs-statement comparison give a fidelity flag per candidate.
  2. type-based search on the elaborated statement: (a) `exact?` on P and on ¬P; (b) FTS over Lean statements by the
     statement's head constants (from the elaborated type), reranked by constant overlap; (c) try to close P / ¬P with the
     top candidate declarations (`exact Foo`, `simpa using Foo`, ...), compiled by Lean.
  3. quick Goedel-Prover-V2 attempt on P and ¬P (short thinking cap + forced `</think>`, 1-2 compiles each).
  4. every closed proof goes through `#print axioms`: standard -> PROVED (FALSE for ¬P), megatheoremAx -> CONDITIONAL.
Only proofs of candidates whose fidelity check says "match" count towards a verdict.
  python3 formalize.py "claim" [--json out.json] [--no-prove] [--prove-secs 360]
"""
import argparse, json, os, re, sys, time, threading, sqlite3, urllib.request, socket
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import llm
from axioms import run_lean, lake_build, classify, P as PROJ
from config import OLL, PLDB, FTS
GOEDEL = os.environ.get("GOEDEL_MODEL", "hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M")
BANNED = re.compile(r"\b(sorry|admit|axiom|implemented_by|extern|unsafe|skipKernelTC|native_decide|debug\.)\b")
PRELUDE_OPEN = "set_option autoImplicit false\nset_option maxHeartbeats 400000\nopen scoped BigOperators Real Nat Topology\n"
_n = [0]; _nl = threading.Lock()

def _fname(tag):
    with _nl: _n[0] += 1; return f"fz_{os.getpid()}_{_n[0]}_{tag}.lean"

def compile_file(body, imports=(), tag="x", timeout=300):
    """write AutoP/<tmp>.lean = import Mathlib + imports + body; returns (output, secs, timed_out, header_lines)"""
    head = "import Mathlib\n" + "".join(f"import {m}\n" for m in imports) + PRELUDE_OPEN
    fn = _fname(tag); out, dt, to = run_lean(fn, head + body, timeout)
    try: os.remove(os.path.join(PROJ, "AutoP", fn))
    except OSError: pass
    return out, dt, to, head.count("\n")

DIAG = re.compile(r"^AutoP/\S+?\.lean:(\d+):(\d+): (error|warning)(?:\([\w.]+\))?: ", re.M)
def diags(out):
    ms = list(DIAG.finditer(out)); res = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(out)
        msg = out[m.end():end]
        msg = re.split(r"\n(?=VD[CT] |'vd_\w+' (?:depends|does not))", msg)[0]
        res.append({"line": int(m.group(1)), "col": int(m.group(2)), "sev": m.group(3), "msg": msg.strip()[:1500]})
    return res

def axioms_of(out):
    r = {}
    for m in re.finditer(r"'(vd_\w+)' depends on axioms: \[(.*?)\]", out, re.S):
        r[m.group(1)] = classify([x.strip().rstrip("✝").strip() for x in m.group(2).split(",") if x.strip()])
    for m in re.finditer(r"'(vd_\w+)' does not depend on any axioms", out): r[m.group(1)] = classify([])
    return r

def build_decls(items):
    """items: [(name, goal_prop, proof_tactics, helpers)] -> (text, {name: (l0, l1)}) with 1-based line ranges relative to body"""
    txt, rng = "", {}
    for name, goal, proof, helpers in items:
        if helpers: txt += helpers.strip() + "\n\n"
        l0 = txt.count("\n") + 1
        txt += f"theorem {name} : {goal} := by\n" + "\n".join("  " + l if l.strip() else "" for l in proof.split("\n")) + "\n"
        rng[name] = (l0, txt.count("\n")); txt += f"#print axioms {name}\n\n"
    return txt, rng

def run_decls(items, imports=(), tag="x", timeout=300):
    """compile a batch of theorems; returns {name: {"ok", "axioms", "errors"}}, raw output, secs"""
    body, rng = build_decls(items); out, dt, to, hl = compile_file(body, imports, tag, timeout)
    D = diags(out); AX = axioms_of(out); res = {}
    for name, (l0, l1) in rng.items():
        errs = [d for d in D if d["sev"] == "error" and l0 + hl <= d["line"] <= l1 + hl + 1]
        ax = AX.get(name)
        ok = (not errs) and ax is not None and ax["status"] != "sorry" and not to
        res[name] = {"ok": ok, "axioms": ax, "errors": [d["msg"] for d in errs][:3], "timeout": to}
    return res, out, dt

# ---------------------------------------------------------------- 1. translation
TRANSLATE = """Translate the mathematical CLAIM into Lean 4 (Lean v4.36.0, current 2026 Mathlib) as {n} candidate closed propositions.
CLAIM: {claim}

Rules:
- FAITHFUL: formalize exactly what the claim says, even if you believe it is false, misstated or missing a hypothesis. Never add hypotheses the claim does not state, never change constants, never weaken or strengthen the conclusion, never "correct" it. A false claim must become a false Lean proposition.
- Each candidate is ONE closed proposition (a Lean term of type Prop): use ∀ / ∃ binders; no `theorem` keyword, no `:=`, no `sorry`, no `by`.
- Use standard Mathlib notions (Nat.Prime, Summable, Filter.Tendsto, SimpleGraph.Colorable, Finset.card, Nat.choose, Real.log, Polynomial, Matrix.charpoly, MeasureTheory.volume, ...). Make implicit conventions explicit and universally quantified, e.g. "every finite graph" = ∀ (V : Type) [Fintype V] (G : SimpleGraph V), ...; "an n-element set" = Finset (Fin n) or a Fintype of card n.
- Mind Lean arithmetic: ℕ subtraction truncates and x/0 = 0; cast to ℤ, ℚ or ℝ where the claim's arithmetic needs it. Write real-number literals with type ascriptions where needed, e.g. (1 : ℝ) / 25.
- Quantify over types as `(V : Type)`, never `Type*` or `Type u` (a universe-polymorphic statement cannot be refuted by a concrete counterexample such as Fin 5).
- Candidates should differ in encoding (Set vs Finset, Fin n vs Fintype, Summable vs Tendsto of partial sums), not in meaning.
- The CONTEXT lists related declarations found in Mathlib/PaperLib. Use it only for vocabulary (names of definitions); do NOT copy hypotheses from it. If the claim needs a notion that exists only in a PaperLib module listed there, you may use it and list that module in "imports".
{context}
Return JSON: {{"candidates": [{{"lean": "<proposition>", "encoding_note": "<one line>"}}], "imports": []}}"""
FIX = """These candidate Lean 4 formalizations of the CLAIM failed to elaborate (Lean v4.36.0, Mathlib 2026; the file has `import Mathlib` and `open scoped BigOperators Real Nat Topology`).
CLAIM: {claim}

{items}
Fix each failing candidate so it elaborates, keeping it a FAITHFUL formalization of the claim exactly as stated (do not add hypotheses or correct the claim). Keep the working ones unchanged.
Return JSON: {{"candidates": [{{"lean": "<proposition>", "encoding_note": "<one line>"}}], "imports": []}} with the same number of candidates, in the same order."""
BACK = """Translate each Lean 4 proposition below into precise mathematical English, as a careful referee would read it.
Say exactly what it states, mentioning every hypothesis, the types of the variables, and any Lean convention that changes the meaning
(ℕ subtraction truncates, x/0 = 0, a type may be empty or infinite, Real.log of a non-positive number is defined, coercions, etc.).
Do not guess what it was meant to say.

{items}
Return JSON: {{"english": ["<translation of [1]>", ...]}}"""
COMPARE = """A mathematical CLAIM was formalized in Lean 4. For each candidate, decide whether the Lean statement says EXACTLY what the claim says.
CLAIM: {claim}

{items}
Verdict per candidate:
- "match": same mathematical content up to harmless encoding (Fin n vs an n-element type, Set vs Finset, equivalent forms).
- "partial": same idea but some difference that changes the meaning slightly (an extra or missing hypothesis, a different constant, a weaker or stronger conclusion, a special case).
- "mismatch": different statement, or degenerate/vacuous because of Lean conventions (ℕ subtraction, division by zero, empty types, wrong quantifier order).
Be strict: the formal statement must be true exactly when the claim is true. Judge against the claim as written, even if the claim is false.
Also say whether you believe the CLAIM itself is true (as a mathematician, independent of Lean).
Return JSON: {{"claim_believed_true": "yes|no|unsure", "results": [{{"id": 1, "fidelity": "match|partial|mismatch", "reason": "one sentence"}}]}}"""

def ask_json_think(msgs, npred=10000, timeout=900):
    """thinking call; if the thinking eats the budget without a JSON answer, retry once without thinking"""
    try:
        c, t = llm.chat(msgs, think=True, fmt="json", npred=npred, timeout=timeout)
        j = llm.parse_json(c)
        if isinstance(j, dict): return j
    except RuntimeError: pass
    return llm.ask_json(msgs, think=False, npred=4000, timeout=600)

def _cands(j, n=3):
    c = [x for x in (j.get("candidates") or []) if isinstance(x, dict) and isinstance(x.get("lean"), str) and x["lean"].strip()][:n]
    for x in c:
        s = x["lean"].strip().strip("`").strip()
        s = re.sub(r"^(theorem|lemma|example)\s+\S*\s*:\s*", "", s); s = re.sub(r"\s*:=\s*(by\s+)?sorry\s*$", "", s)
        x["lean"] = re.sub(r"\bType(\*|\s+_|\s+u\w*|\s+v\w*)(?![\w'])", "Type", s)
    imps = [m for m in (j.get("imports") or []) if isinstance(m, str) and re.match(r"^PaperLib(\.[\w']+)+$", m)][:2]
    return c, imps

INFO = """
set_option pp.funBinderTypes true in
open Lean Elab Command in
#eval show CommandElabM Unit from do
  let env ← getEnv
  for n in [{names}] do
    match env.find? n with
    | some ci => logInfo m!"VDC {{n}} :: {{ci.type.getUsedConstants.toList}} ::END"; logInfo m!"VDT {{n}} :: {{ci.type}} ::END"
    | none => pure ()
"""
def elaborate(cands, imports):
    """compile `theorem vd_c<i> : P := by sorry` for each candidate; returns per-candidate {ok, errors, consts, pp}"""
    items = [(f"vd_c{i}", c["lean"], "sorry", "") for i, c in enumerate(cands)]
    body, rng = build_decls(items)
    body += INFO.format(names=", ".join(f"`vd_c{i}" for i in range(len(cands))))
    out, dt, to, hl = compile_file(body, imports, "elab", 240)
    D = diags(out); res = []
    C = {m.group(1): m.group(2) for m in re.finditer(r"VDC (vd_c\d+) :: \[(.*?)\] ::END", out, re.S)}
    T = {m.group(1): " ".join(m.group(2).split()) for m in re.finditer(r"VDT (vd_c\d+) :: (.*?) ::END", out, re.S)}
    for i, c in enumerate(cands):
        l0, l1 = rng[f"vd_c{i}"]
        errs = [d["msg"] for d in D if d["sev"] == "error" and l0 + hl <= d["line"] <= l1 + hl + 1]
        consts = [x.strip() for x in C.get(f"vd_c{i}", "").split(",") if x.strip()]
        if "sorryAx" in consts and not errs: errs = ["statement elaborated with errors (sorryAx in type)"]
        if to: errs = errs or ["timeout"]
        res.append({"ok": not errs and f"vd_c{i}" in T, "errors": errs[:3], "consts": consts, "pp": T.get(f"vd_c{i}", "")})
    return res, dt

UNK = re.compile(r"(?:Unknown (?:identifier|constant)|unknown (?:identifier|constant)|Unknown name)\s*[`'‘]([^`'’]+)[`'’]")
_fts = None
def name_hints(errs, k=5):
    """real declaration names resembling unknown identifiers in the errors (Mathlib FTS over names)"""
    global _fts
    if not FTS or not os.path.isfile(FTS): return ""
    _fts = _fts or sqlite3.connect(f"file:{FTS}?mode=ro", uri=True, check_same_thread=False)
    out = []
    for u in list(dict.fromkeys(UNK.findall("\n".join(errs))))[:3]:
        toks = [t for t in re.split(r"[._\s]+", u) if len(t) > 1]
        if not toks: continue
        q = " AND ".join('nametok:"' + t.replace('"', "") + '"' for t in toks[-3:])
        try: names = [r[0] for r in _fts.execute("select fullname from p where p match ? and repo in ('Mathlib','Batteries') limit ?", (q, k))]
        except sqlite3.Error: names = []
        if names: out.append(f"(`{u}` does not exist; existing names: {', '.join(names)})")
    return "\n".join(out)

def translate(claim, n=3, rounds=3, context="", log=print):
    t0 = time.time(); hist = []
    j = ask_json_think([{"role": "user", "content": TRANSLATE.format(claim=claim, n=n, context=context)}])
    cands, imps = _cands(j, n)
    if not cands: return {"candidates": [], "imports": [], "rounds": [], "secs": round(time.time() - t0, 1)}
    best = {}
    for rd in range(rounds + 1):
        if imps:
            ok, msg, _ = lake_build(imps, timeout=1200)
            if not ok: log(f"translate: import build failed ({imps}); dropping imports"); imps = []
        E, dt = elaborate(cands, imps)
        hist.append({"round": rd, "candidates": [c["lean"] for c in cands], "ok": [e["ok"] for e in E], "compile_secs": dt})
        for c, e in zip(cands, E):
            if e["ok"] and c["lean"] not in best: best[c["lean"]] = dict(c, **e, imports=list(imps))
        log(f"translate round {rd}: {sum(e['ok'] for e in E)}/{len(E)} elaborate")
        if all(e["ok"] for e in E) or len(best) >= 2 or rd == rounds: break
        items = ""
        for i, (c, e) in enumerate(zip(cands, E), 1):
            items += f"[{i}] {c['lean']}\n" + ("    elaborates OK\n" if e["ok"] else "    ERRORS:\n" + "\n".join("    " + x[:700].replace("\n", "\n    ") for x in e["errors"]) + "\n" + name_hints(e["errors"]) + "\n")
        j = llm.ask_json([{"role": "user", "content": FIX.format(claim=claim, items=items)}], think=False, npred=3000, timeout=600)
        c2, i2 = _cands(j, n)
        if not c2: break
        cands = c2; imps = i2 or imps
    good = list(best.values())[:n]
    return {"candidates": good, "imports": imps, "rounds": hist, "secs": round(time.time() - t0, 1)}

def fidelity(claim, cands):
    if not cands: return "unsure"
    items = "\n".join(f"[{i}] {c['pp'] or c['lean']}" for i, c in enumerate(cands, 1))
    j = llm.ask_json([{"role": "user", "content": BACK.format(items=items)}], think=False, npred=2500, timeout=600)
    eng = [x for x in (j.get("english") or []) if isinstance(x, str)] if isinstance(j, dict) else []
    for c, e in zip(cands, eng): c["back"] = e
    items = "\n\n".join(f"[{i}] Lean: {c['pp'] or c['lean']}\n    Reading: {c.get('back', '')}" for i, c in enumerate(cands, 1))
    j = ask_json_think([{"role": "user", "content": COMPARE.format(claim=claim, items=items)}])
    for r in (j.get("results") or []) if isinstance(j, dict) else []:
        try:
            c = cands[int(r["id"]) - 1]; f = str(r.get("fidelity", "")).lower().strip()
            c["fidelity"] = f if f in ("match", "partial", "mismatch") else "mismatch"; c["fidelity_reason"] = r.get("reason", "")
        except Exception: pass
    for c in cands: c.setdefault("fidelity", "mismatch"); c.setdefault("fidelity_reason", "(no judgement returned)")
    b = str(j.get("claim_believed_true", "unsure")).lower() if isinstance(j, dict) else "unsure"
    return b if b in ("yes", "no") else "unsure"

# ---------------------------------------------------------------- 2. type-based search
STOP = {"Nat", "Int", "Real", "Rat", "Complex", "Eq", "Ne", "Not", "And", "Or", "Iff", "Exists", "True", "False", "LE.le", "LT.lt", "GE.ge", "GT.gt",
        "HAdd.hAdd", "HSub.hSub", "HMul.hMul", "HDiv.hDiv", "HPow.hPow", "HMod.hMod", "Neg.neg", "OfNat.ofNat", "Nat.cast", "Int.cast", "NatCast.natCast",
        "IntCast.intCast", "Membership.mem", "Set", "Finset", "Fintype", "Fin", "setOf", "Set.ofPred", "Prop", "Bool", "Decidable", "DecidableEq", "Inv.inv",
        "instHAdd", "instHMul", "instHSub", "instHDiv", "instHPow", "instOfNat", "instOfNatNat", "Monoid.npow", "Real.instLE", "Real.instLT", "Unit", "id", "Fintype.card", "Finset.card"}
def key_consts(consts):
    out = []
    for c in consts:
        last = c.split(".")[-1]
        if c in STOP or "inst" in c.lower().replace("instance", "") and any(p.startswith("inst") for p in c.split(".")) or re.match(r"^to[A-Z]", last) \
           or c.split(".")[0] in ("SummationFilter",) or last in ("pseudoMetricSpace", "normedField", "nontriviallyNormedField") or last in ("mk", "rec", "casesOn") or re.match(r"^_", last): continue
        out.append(c)
    return out

class TypeSearch:
    def __init__(self):
        ro = lambda p: sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False) if p and os.path.isfile(p) else None
        self.pl, self.fts = ro(PLDB), ro(FTS)
    def _df(self, conn, tok):
        try:
            r = conn.execute("select count(*) from (select rowid from p where p match ? limit 20000)", ('stmt:"' + tok + '"',)).fetchone()
            return r[0]
        except sqlite3.Error: return 10**9
    def search(self, consts, S, k=12):
        """FTS over statements: AND of the rarest head-constant tokens (relaxing until hits), rerank by constant overlap"""
        kc = key_consts(consts)
        toks = list(dict.fromkeys(t for c in kc for t in [c.split(".")[-1]] if len(t) > 1 and re.match(r"^[\w']+$", t)))
        if not toks: return []
        allt = set(toks) | {c.split(".")[-1] for c in consts}
        hits = {}
        for conn, src in ((self.fts, "repo"), (self.pl, "PaperLib")):
            if conn is None: continue
            ranked = sorted(toks, key=lambda t: self._df(conn, t))[:5]
            for m in range(len(ranked), 0, -1):
                q = " AND ".join('stmt:"' + t + '"' for t in ranked[:m])
                try:
                    rows = conn.execute("select rowid, fullname, repo, path, line, stmt from p where p match ? order by bm25(p, 1.0, 1.0, 2.0) limit 60", (q,)).fetchall()
                except sqlite3.Error: rows = []
                for rid, fn, repo, path, line, stmt in rows:
                    h = S.pl_hit(rid) if src == "PaperLib" else S.repo_hit(fn, repo, path, line, stmt)
                    if not h or h["source"] not in ("Mathlib", "Batteries", "PaperLib"): continue
                    st = set(re.findall(r"[\w']+", h["stmt"] or ""))
                    ov = len(allt & st) / max(1, len(allt)); extra = len({t for t in st if t[:1].isupper()} - allt)
                    sc = ov - 0.03 * extra + 0.05 * m - (0.3 if h["mega"] or h["mega_cor"] else 0) + (0.05 if h["source"] == "Mathlib" else 0)
                    key = (h["source"], h["fullname"])
                    if key not in hits or hits[key][0] < sc: hits[key] = (sc, h)
                if len(rows) >= 15: break
        return [h for _, h in sorted(hits.values(), key=lambda x: -x[0])][:k]

CLOSERS = ["exact {f}", "simpa using {f}", "(intros; simp_all [{f}])", "(apply {f} <;> assumption)", "exact fun h => absurd ({f}) (by simpa using h)"]
def closer_items(goal, names, tag):
    items = []
    for j, f in enumerate(names):
        tac = "first\n" + "\n".join("  | " + c.format(f=f) for c in CLOSERS)
        items.append((f"vd_{tag}{j}", goal, tac, ""))
    return items

def type_steps(stmt, imports, consts, S, TS, log=print, extra_hits=()):
    """(a) exact? on P and ¬P, (b) type-shape search, (c) close P / ¬P with the top declarations. Returns dict with proofs found."""
    t0 = time.time(); neg = f"¬ ({stmt})"; found = []
    cands = TS.search(consts, S, k=10)
    pool, seen = [], set()
    for h in cands[:7] + [h for h in extra_hits if h["source"] in ("Mathlib", "Batteries", "PaperLib")][:7]:
        if (h["source"], h["fullname"]) not in seen: seen.add((h["source"], h["fullname"])); pool.append(h)
    pl_mods = list(dict.fromkeys(h["module"] for h in pool if h["source"] == "PaperLib" and h["module"]))[:5]
    if pl_mods:
        ok, msg, _ = lake_build(pl_mods, timeout=1200)
        if not ok:
            keep = []
            for m in pl_mods:
                if lake_build([m], timeout=600)[0]: keep.append(m)
            pl_mods = keep
    usable = [h for h in pool if h["source"] != "PaperLib" or h["module"] in pl_mods][:14]
    names = [h["fullname"] for h in usable]
    def ex_job():
        items = [("vd_xp", stmt, "set_option maxHeartbeats 1000000 in\nexact?", ""), ("vd_xn", neg, "set_option maxHeartbeats 1000000 in\nexact?", "")]
        # set_option ... in <tactic> is valid tactic syntax
        return run_decls(items, imports, "exq", 300)
    def cl_job():
        if not names: return {}, "", 0
        items = closer_items(stmt, names, "p") + closer_items(neg, names, "n")
        return run_decls(items, list(imports) + [m for m in pl_mods if m not in imports], "cls", 300)
    with ThreadPoolExecutor(2) as ex:
        fx, fc = ex.submit(ex_job), ex.submit(cl_job)
        (rx, ox, dx), (rc, oc, dc) = fx.result(), fc.result()
    for name, goal in (("vd_xp", "statement"), ("vd_xn", "negation")):
        r = rx.get(name, {})
        if r.get("ok"):
            a = ox.find("'vd_xp' "); seg = ox[:a] if goal == "statement" else ox[a:] if a >= 0 else ox
            tries = re.findall(r"Try this:\s*(?:\[apply\]\s*)?([^\n]+)", seg)
            proof = tries[0] if tries else "exact?"
            found.append({"goal": goal, "method": "exact?", "proof": proof.strip(), "axioms": r["axioms"]})
    for j, f in enumerate(names):
        for tg, goal in (("p", "statement"), ("n", "negation")):
            r = rc.get(f"vd_{tg}{j}", {})
            if r.get("ok"):
                found.append({"goal": goal, "method": "closer", "using": f, "proof": f"first | exact {f} | simpa using {f} | ...", "axioms": r["axioms"],
                              "decl": {k2: usable[j][k2] for k2 in ("source", "fullname", "module", "url", "mega")}})
    return {"type_hits": [{"source": h["source"], "name": h["fullname"], "module": h["module"], "url": h["url"], "mega": h["mega"],
                           "stmt": " ".join((h["stmt"] or "").split())[:300]} for h in cands],
            "proofs": found, "secs": round(time.time() - t0, 1), "exact_secs": dx, "closer_secs": dc}

# ---------------------------------------------------------------- 3. Goedel quick proof attempt
GPROMPT = """Complete the following Lean 4 code:

```lean4
{code}```

Before producing the Lean 4 code to formally prove the given theorem, provide a detailed proof plan outlining the main proof steps and strategies.
The plan should highlight key ideas, intermediate lemmas, and proof structures that will guide the construction of the final formal proof.
"""
GFIX = """The proof (Round {k}) is not correct. Following is the compilation error message.

{err}

Before producing the Lean 4 code to formally prove the given theorem, provide a detailed analysis of the error message.
"""
def _stream(body, url, deadline, field):
    out = ""; r = urllib.request.urlopen(urllib.request.Request(OLL + url, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=90)
    th = ""
    try:
        for line in r:
            if not line.strip(): continue
            d = json.loads(line)
            if field == "chat":
                m = d.get("message", {}); out += m.get("content", ""); th += m.get("thinking", "")
            else: out += d.get("response", "")
            if time.time() > deadline or d.get("done"): break
            if field == "gen" and "```" in out: break
    finally: r.close()
    return out, th

def goedel_once(msgs, deadline, think_tokens=1500, code_tokens=900):
    """thinking capped by tokens/time; if no code block, close </think> ourselves and force the code (raw continuation)"""
    body = {"model": GOEDEL, "messages": msgs, "stream": True, "think": True, "keep_alive": "30m",
            "options": {"num_ctx": 32768, "num_predict": think_tokens, "temperature": 0.6}}
    try: content, thinking = _stream(body, "/api/chat", deadline - 60, "chat")
    except (OSError, socket.timeout, ValueError) as e: content, thinking = "", ""
    if re.search(r"```lean4?\s*\n.*?:=\s*by", content, re.S): return content
    hist = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in msgs)
    prompt = hist + "<|im_start|>assistant\n<think>\n" + (thinking or content).strip()[-12000:] + "\n\nI have thought enough; now I will write the final Lean 4 proof.\n</think>\n\n```lean4\n"
    body = {"model": GOEDEL, "prompt": prompt, "raw": True, "stream": True, "keep_alive": "30m",
            "options": {"num_ctx": 32768, "num_predict": code_tokens, "temperature": 0.3, "stop": ["<|im_end|>"]}}
    try: out, _ = _stream(body, "/api/generate", max(deadline, time.time() + 60), "gen")
    except (OSError, socket.timeout, ValueError): out = ""
    return "```lean4\n" + out + ("" if out.rstrip().endswith("```") else "\n```")

def split_proof(code):
    """last lean block -> (helpers, proof tactics) for the theorem vd_goal (or the last theorem in the block)"""
    blocks = re.findall(r"```lean4?\s*\n(.*?)```", code, re.S)
    for b in reversed(blocks):
        ms = list(re.finditer(r"(?m)^\s*(?:theorem|lemma)\s+vd_goal\b", b)) or list(re.finditer(r"(?m)^\s*(?:theorem|lemma|example)\b", b))
        if not ms: continue
        m = ms[-1]; before, after = b[:m.start()], b[m.start():]
        k = re.search(r":=\s*by\b", after)
        if not k: continue
        proof = after[k.end():]
        lines = proof.split("\n")
        while lines and not lines[0].strip(): lines.pop(0)
        if not lines: continue
        ind = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
        proof = "\n".join(l[ind:] if l.strip() else "" for l in lines).rstrip()
        keep = [l for l in before.split("\n") if not re.match(r"\s*(import|open\s|set_option\s+\S+\s+\S+\s*$|--)", l)]
        helpers = re.sub(r"/-.*?-/", "", "\n".join(keep), flags=re.S).strip()
        return helpers, proof
    return None, None

def strip_comments(s): return re.sub(r"--[^\n]*", "", re.sub(r"/-.*?-/", "", s, flags=re.S))

def goedel_prove(goal, imports, hints, secs, log=print, label="statement"):
    t0 = time.time(); deadline = t0 + secs; tries = []
    hint = "".join(f"-- {h}\n" for h in hints[:6])
    code = "import Mathlib\n" + "".join(f"import {m}\n" for m in imports) + "open scoped BigOperators Real Nat Topology\n\n" + \
           (("-- Possibly useful lemmas (from search):\n" + hint + "\n") if hints else "") + f"theorem vd_goal : {goal} := by\n  sorry\n"
    base = [{"role": "user", "content": GPROMPT.format(code=code)}]; msgs = list(base)
    for k in range(2):
        left = deadline - time.time()
        if left < 90: break
        tt = int(min(2500, max(400, (left - 60) * 7)))   # ~7 tok/s on a DGX Spark-class box
        out = goedel_once(msgs, deadline, think_tokens=tt)
        helpers, proof = split_proof(out)
        if not proof: tries.append({"round": k, "parse_fail": True}); continue
        if BANNED.search(strip_comments(proof + "\n" + (helpers or ""))): tries.append({"round": k, "rejected": "banned token"}); err = "error: sorry/admit/axiom/native_decide are not allowed."
        else:
            r, o, dt = run_decls([("vd_g", goal, proof, helpers or "")], imports, "gdl", 240); r = r["vd_g"]
            tries.append({"round": k, "ok": r["ok"], "compile_secs": dt, "errors": r["errors"][:2]})
            if r["ok"]:
                return {"goal": label, "method": "goedel", "proof": ((helpers + "\n\n") if helpers else "") + proof, "axioms": r["axioms"], "tries": tries, "secs": round(time.time() - t0, 1)}
            err = "\n\n".join(r["errors"]) or "error: the proof does not close the goal"
        prev = "```lean4\n" + ((helpers + "\n\n") if helpers else "") + f"theorem vd_goal : {goal} := by\n" + "\n".join("  " + l for l in (proof or "").split("\n")) + "\n```"
        msgs = base + [{"role": "assistant", "content": prev}, {"role": "user", "content": GFIX.format(k=k, err=err[:4000])}]
    return {"goal": label, "method": "goedel", "failed": True, "tries": tries, "secs": round(time.time() - t0, 1)}

# ---------------------------------------------------------------- pipeline
def formal_verdict(proofs):
    """proofs: faithful-candidate proofs only. -> (verdict or None, evidence list, warnings)"""
    std = lambda g: [p for p in proofs if p["goal"] == g and p["axioms"] and p["axioms"]["status"] == "standard"]
    cond = lambda g: [p for p in proofs if p["goal"] == g and p["axioms"] and p["axioms"]["status"] in ("megatheorem", "other")]
    ps, ns, pc, nc = std("statement"), std("negation"), cond("statement"), cond("negation")
    if ps and ns: return None, ps + ns, ["CONFLICT: the statement and its negation were both proved for faithful candidates (inconsistent translations); check by hand."]
    if ps: return "PROVED", ps, []
    if ns: return "FALSE", ns, []
    if pc and not nc: return "CONDITIONAL", pc, []
    if nc and not pc: return "CONDITIONAL_FALSE", nc, ["the negation was proved only from unproved megatheorems / non-standard axioms"]
    return None, [], []

def run(claim, S=None, prove=True, prove_secs=360, n=3, log=print, context_hits=None, max_work=2):
    T0 = time.time(); t = {}
    from search import Searcher, body
    S = S or Searcher(use_emb=False); TS = TypeSearch()
    hits = context_hits if context_hits is not None else S.search([claim], k=8)
    ctx = "CONTEXT (related declarations; vocabulary only):\n" + "\n".join(
        f"- {g['rep']['fullname']} [{g['rep']['source']}{', module ' + g['rep']['module'] if g['rep']['source'] == 'PaperLib' else ''}]: {body(g['rep']['stmt'])[:220]}" for g in hits[:8]) if hits else ""
    tr = translate(claim, n=n, context=ctx, log=log); t["translate"] = tr["secs"]
    cands = tr["candidates"]; t1 = time.time(); believed = fidelity(claim, cands); t["fidelity"] = round(time.time() - t1, 1)
    for c in cands: log(f"candidate [{c['fidelity']}]: {c['lean'][:160]}")
    # faithful first; among those, shorter statements (named Mathlib notions give better head constants and easier proofs)
    order = sorted(range(len(cands)), key=lambda i: ({"match": 0, "partial": 1}.get(cands[i]["fidelity"], 2), len(cands[i]["lean"])))
    work = [i for i in order if cands[i]["fidelity"] == "match"][:max_work] or order[:1]
    allproofs = []; t2 = time.time(); ts_out = {}
    for i in work:
        c = cands[i]; r = type_steps(c["lean"], c["imports"], c["consts"], S, TS, log=log, extra_hits=[g["rep"] for g in hits]); ts_out[i] = r
        for p in r["proofs"]: p["candidate"] = i; allproofs.append(p)
        log(f"type steps cand {i}: {len(r['type_hits'])} type hits, proofs: {[(p['goal'], p['method'], p['axioms']['status']) for p in r['proofs']]}")
        if any(p["axioms"]["status"] == "standard" for p in r["proofs"]): break
    t["type_search"] = round(time.time() - t2, 1)
    t3 = time.time(); gd = []
    if prove and prove_secs > 0 and work and not any(p["axioms"]["status"] == "standard" for p in allproofs):
        i = work[0]; c = cands[i]
        hints = [f"{h['name']} : {h['stmt'][:200]}" for h in ts_out.get(i, {}).get("type_hits", [])[:6]]
        order2 = [(c["lean"], "statement"), (f"¬ ({c['lean']})", "negation")]
        if believed == "no": order2.reverse()
        for (goal, label), share in zip(order2, (0.8 if believed in ("yes", "no") else 0.5, 1.0)):
            left = prove_secs - (time.time() - t3)
            g = goedel_prove(goal, c["imports"], hints, left * share, log=log, label=label); g["candidate"] = i; gd.append(g)
            log(f"goedel {label}: {'proved' if not g.get('failed') else 'failed'} ({g['secs']} s)")
            if not g.get("failed"): allproofs.append(g); break
    t["prove"] = round(time.time() - t3, 1)
    faithful = [p for p in allproofs if cands[p["candidate"]]["fidelity"] == "match"]
    fv, evid, warn = formal_verdict(faithful)
    unf = [p for p in allproofs if p not in faithful]
    if unf: warn.append(f"{len(unf)} proof(s) found for candidates whose fidelity check did not say 'match'; not used for the verdict.")
    if cands and not any(c["fidelity"] == "match" for c in cands): warn.append("no candidate formalization was judged faithful to the claim.")
    if not cands: warn.append("no candidate formalization elaborated in Lean.")
    t["total"] = round(time.time() - T0, 1)
    return {"claim": claim, "believed_true": believed, "formal_verdict": fv, "evidence": evid, "warnings": warn, "proofs": allproofs,
            "candidates": [{k2: c.get(k2) for k2 in ("lean", "pp", "imports", "encoding_note", "back", "fidelity", "fidelity_reason", "consts")} for c in cands],
            "translation_rounds": tr["rounds"], "type_steps": {str(k2): {kk: v for kk, v in r.items() if kk != "proofs"} for k2, r in ts_out.items()},
            "goedel": gd, "timing_s": t, "models": {"translator": llm.JUDGE, "prover": GOEDEL}}

def context_from_base(base, S, k=24):
    """retrieval candidates for the formal step, from a finished judge run: its evidence first, then the closest rejected
    candidates, then the rest of the same retrieval (re-run from the stored expansion, so CLI and test runs agree)"""
    ex = base.get("expansion") or {}
    groups = S.search((ex.get("queries") or [base["claim"]]) + ([base["claim"]] if len(base["claim"]) < 400 else []), ex.get("lean_names") or [], k=k)
    pri = {e["name"]: i for i, e in enumerate((base.get("evidence") or []) + (base.get("rejected_candidates") or []))}
    return sorted(groups, key=lambda g: pri.get(g["rep"]["fullname"], 999))

def run_with_base(claim, base, S, **kw):
    """after a judge run: when the judge already has a decisive verdict (PROVED / FALSE), the formal step is a cross-check only:
    one candidate through type search and no Goedel attempt (saves ~5-8 min); otherwise the full step"""
    if base.get("verdict") in ("PROVED", "FALSE"): kw["prove_secs"] = 0; kw.setdefault("max_work", 1)
    return run(claim, S=S, context_hits=context_from_base(base, S), **kw)

def summary_lines(fz):
    """short text block for the verdict report"""
    o = [f"### Formalization: {fz['formal_verdict'] or 'no decisive formal result'}"]
    for i, c in enumerate(fz["candidates"]):
        o.append(f"- candidate {i} [{c['fidelity']}]: `{c['lean'][:300]}`" + (f" (imports {', '.join(c['imports'])})" if c.get("imports") else ""))
        if c.get("back"): o.append(f"  reads as: {c['back'][:300]}")
        if c["fidelity"] != "match": o.append(f"  FIDELITY {c['fidelity'].upper()}: {c.get('fidelity_reason', '')[:250]}")
    for p in fz["proofs"]:
        a = p["axioms"]; how = p["method"] + (f" using {p['using']}" if p.get("using") else "")
        o.append(f"- proved the {p['goal']} of candidate {p['candidate']} by {how}; axioms: {a['status']}" + (f" (megatheorems: {', '.join(a['megatheorems'])})" if a.get("megatheorems") else "")
                 + (f"\n  ```lean\n  {p['proof'][:400]}\n  ```" if p["method"] != "closer" else ""))
    for w in fz["warnings"]: o.append(f"- note: {w}")
    th = next(iter(fz["type_steps"].values()), {}).get("type_hits", [])[:3]
    if th: o.append("- top type-shape matches: " + "; ".join(f"`{h['name']}` ({h['source']})" for h in th))
    o.append(f"_formalize time {fz['timing_s'].get('total')} s (translate {fz['timing_s'].get('translate')}, fidelity {fz['timing_s'].get('fidelity')}, type search {fz['timing_s'].get('type_search')}, prove {fz['timing_s'].get('prove')})_")
    return o

def merge(base, fz):
    """combine the retrieval+judge verdict with the formal result; returns a new result dict"""
    r = dict(base); r["formal"] = fz; fv = fz["formal_verdict"]; bv = base["verdict"]; r["warnings"] = list(base.get("warnings", [])) + list(fz["warnings"])
    if fv == "CONDITIONAL_FALSE": fv = None
    newv = bv
    if fv in ("PROVED", "FALSE"):
        if bv in ("UNKNOWN", "CONDITIONAL") or bv == fv: newv = fv
        else: r["warnings"].append(f"CONFLICT: the judge said {bv} but a faithful formalization's {'statement' if fv == 'PROVED' else 'negation'} was proved in Lean; kept {bv}, check by hand.")
    elif fv == "CONDITIONAL" and bv == "UNKNOWN": newv = "CONDITIONAL"
    if newv != bv:
        e = fz["evidence"][0]; a = e["axioms"]
        how = e["method"] + (f" using {e['using']}" if e.get("using") else "")
        r["why"] = (f"a faithful Lean formalization ({'its negation' if e['goal'] == 'negation' else 'the statement'}) was proved by {how}; axioms: {a['status']}"
                    + (f", megatheorems {', '.join(a['megatheorems'])}" if a.get("megatheorems") else "") + f". (judge alone: {bv})")
    r["verdict"] = newv; r["verdict_judge"] = bv
    tm = dict(base.get("timing_s", {})); tm["formalize"] = fz["timing_s"]["total"]; tm["total"] = round(tm.get("total", 0) + fz["timing_s"]["total"], 1); r["timing_s"] = tm
    return r

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("claim"); ap.add_argument("--json"); ap.add_argument("--no-prove", action="store_true")
    ap.add_argument("--prove-secs", type=float, default=360); a = ap.parse_args()
    fz = run(a.claim, prove=not a.no_prove, prove_secs=a.prove_secs, log=lambda *x: print("..", *x, file=sys.stderr))
    print("\n".join(summary_lines(fz)))
    if a.json: json.dump(fz, open(a.json, "w"), indent=1, ensure_ascii=False)
