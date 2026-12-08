#!/usr/bin/env python3
"""Theorem verdict prototype: is an informal claim formally established in Lean (PaperLib / Mathlib / other indexed repos)?
  python3 verdict.py "claim" [--arxiv 2501.01234] [--title "paper title"] [--json out.json] [--md out.md] [--no-emb] [-q]
Pipeline: LLM query expansion (+ negation) -> hybrid retrieval (BM25 + nomic) -> duplicate collapse -> strict LLM judge (batched)
-> confirm accepted matches one by one (thinking on) -> kernel `#print axioms` on accepted matches -> PROVED / CONDITIONAL / FALSE / UNKNOWN."""
import argparse, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import llm, axioms
from search import Searcher, body
ACCEPT = ("exact", "stronger"); CONF = {"high": 3, "medium": 2, "low": 1}
EXPAND = """You help search Lean 4 libraries (Mathlib and PaperLib, a large library of formalized research mathematics) for a mathematical claim.
Claim: {claim}
{extra}
Return JSON with keys:
 "restatement": the claim restated precisely, with every hypothesis explicit. Restate it FAITHFULLY even if you believe it is false: never correct it, never add hypotheses the claim does not state,
 "names": the usual name(s) of this theorem or conjecture (e.g. "Erdős–Ko–Rado theorem", "Hilton–Milner theorem"); [] if you are not sure,
 "queries": 4 search queries: (1) a plain-English description including the usual name if you are sure of it, (2) key mathematical terms only,
            (3) Lean/Mathlib-style vocabulary (identifiers such as Finset, card, choose, Nat.Prime, Intersecting, Summable, riemannZeta, Colorable, IsTree),
            (4) a one-line docstring as a Lean library author would write for this theorem, e.g. "**Name**: every ... satisfies ...",
 "lean_names": up to 6 plausible Lean declaration names in snake_case or Mathlib style (e.g. "erdos_ko_rado", "Nat.exists_infinite_primes"),
 "negation": the precise mathematical negation of the claim,
 "negation_queries": 2 search queries aimed at a Lean proof of the negation or of a counterexample (Lean vocabulary welcome)."""
JUDGE_SYS = """You are a strict referee comparing an informal mathematical CLAIM with formal Lean 4 statements (CANDIDATES).
For each candidate give the logical relation of the LEAN statement to the CLAIM:
- "exact": the same mathematical content, up to harmless encoding (Fin n vs a Fintype of cardinality n, equivalent forms of an inequality, etc.).
- "stronger": the Lean statement implies the claim directly (more general, fewer hypotheses, or a stronger conclusion), so the claim follows by specializing it.
- "weaker": the claim implies the Lean statement but not conversely (the Lean statement has an extra hypothesis, is a special case, has a weaker bound, gives only one direction of an iff, or only asserts that some constant exists where the claim gives a specific value).
- "negation": the Lean statement implies that the claim is FALSE (it proves the negation of the claim or exhibits a counterexample to it).
- "different": anything else: related lemmas, auxiliary steps, definitions, constructions, statements about other objects.
Judge against the CLAIM as written; the "precise restatement" is only a hint and, if it disagrees with the CLAIM, the CLAIM wins. A Lean statement that proves the opposite of the claim (e.g. ¬ ... when the claim asserts ...) is "negation", never "exact".
Be strict. A hypothesis present in Lean but absent from the claim makes the Lean statement weaker (or different), never exact. A claim with a missing hypothesis that is needed for truth is not matched by a Lean theorem that has that hypothesis. Changed constants, quantifier order or meaning -> not exact.
Lean statements may use custom definitions (e.g. IsWagnerPlanar, starFamily); accept them only if their name/docstring plausibly mean the standard notion, and lower your confidence if unsure.
Section `variable`s and the theorem keyword may be missing; assume omitted variables are generic. Natural-number subtraction and division truncate; take that into account.
Confidence: "high" only if you are sure. Reason: one short sentence naming the decisive difference or agreement."""
def cand_text(i, g, n=900):
    h = g["rep"]; s = " ".join((h["stmt"] or "").split())
    tag = " [megatheorem: an axiom-backed cited result]" if h["mega"] else ""
    doc = (" Docstring: " + " ".join(h["doc"].split())[:300]) if h["doc"] else ""
    return f"[{i}] {h['fullname']} ({h['source']}){tag}\n{s[:n]}{doc}"
def expand(claim, extra=""):
    j = llm.ask_json([{"role": "user", "content": EXPAND.format(claim=claim, extra=extra)}], npred=1500)
    q = [x for x in j.get("queries", []) if isinstance(x, str)][:4] or [claim]
    q += [x for x in j.get("names", []) if isinstance(x, str)][:2]
    nq = [x for x in j.get("negation_queries", []) if isinstance(x, str)][:2]
    names = [x for x in j.get("lean_names", []) if isinstance(x, str) and re.match(r"^[\w.']+$", x)][:6]
    return {"restatement": j.get("restatement", claim), "queries": q, "lean_names": names, "negation": j.get("negation", ""), "negation_queries": nq}
def judge_batch(claim, ex, groups, start):
    lines = "\n\n".join(cand_text(start + k, g) for k, g in enumerate(groups))
    msg = (f"CLAIM: {claim}\nPrecise restatement: {ex['restatement']}\nNegation of the claim: {ex['negation']}\n\nCANDIDATES:\n{lines}\n\n"
           'Return JSON {"results": [{"id": <number>, "relation": "exact|stronger|weaker|negation|different", "confidence": "high|medium|low", "reason": "..."}]} with one entry per candidate.')
    j = llm.ask_json([{"role": "system", "content": JUDGE_SYS}, {"role": "user", "content": msg}], npred=3000, timeout=900)
    res = j.get("results", []) if isinstance(j, dict) else j
    out = {}
    for r in res or []:
        try: out[int(r["id"])] = {"relation": str(r.get("relation", "different")).lower().strip(), "confidence": str(r.get("confidence", "low")).lower(), "reason": r.get("reason", "")}
        except Exception: pass
    return out
def confirm(claim, ex, g):
    msg = (f"CLAIM: {claim}\n\nCANDIDATE:\n{cand_text(1, g, 2500)}\n\n"
           "Check carefully, hypothesis by hypothesis and in the conclusion, whether the Lean statement matches the claim. "
           'Return JSON {"relation": "exact|stronger|weaker|negation|different", "confidence": "high|medium|low", "reason": "one sentence"}.')
    j = llm.ask_json([{"role": "system", "content": JUDGE_SYS}, {"role": "user", "content": msg}], think=True, npred=6000, timeout=900)
    return {"relation": str(j.get("relation", "different")).lower().strip(), "confidence": str(j.get("confidence", "low")).lower(), "reason": j.get("reason", "")}
def ev(g, j, ax=None, which=None):
    h = which or g["rep"]
    return {"name": h["fullname"], "source": h["source"], "module": h["module"], "file": f"{h['path']}:{h['line']}", "url": h["url"],
            "kind": h["kind"], "megatheorem": h["mega"], "paper_title": (h.get("paper") or {}).get("title"), "statement": " ".join((h["stmt"] or "").split())[:1500],
            "duplicates": [f"{d['source']}:{d['fullname']}" for d in [g["rep"]] + g["dups"] if d["fullname"] != h["fullname"]][:12],
            "relation": j.get("relation"), "confidence": j.get("confidence"), "reason": j.get("reason"), "axioms": ax}
def best_axioms(S, g):
    """axiom-check the representative; if it is not standard, try duplicates (and PaperLib verbatim duplicates) for an axiom-free copy"""
    tried = []; mem = [g["rep"]] + g["dups"]
    for h in mem[:4]:
        a = axioms.check(h); tried.append((h, a))
        if a["status"] == "standard": return h, a, tried
    if g["rep"]["source"] == "PaperLib":
        for h in S.dup_names(g["rep"], 6)[:4]:
            g["dups"].append(h); a = axioms.check(h); tried.append((h, a))
            if a["status"] == "standard": return h, a, tried
    order = {"megatheorem": 0, "other": 1, "unchecked": 2, "sorry": 3, "error": 4}
    h, a = min(tried, key=lambda x: order.get(x[1]["status"], 9)); return h, a, tried
def run(claim, arxiv=None, title=None, use_emb=True, k=24, log=print, S=None):
    T = time.time(); S = S or Searcher(use_emb=use_emb); t = {}; st0 = dict(llm.STATS)
    extra = (f"Paper: arXiv {arxiv}\n" if arxiv else "") + (f"Paper title: {title}\n" if title else "")
    ex = expand(claim, extra); t["expand"] = time.time() - T; log(f"expanded: {ex['queries']} names={ex['lean_names']}")
    t1 = time.time(); qs = ex["queries"] + ([title] if title else []) + ([claim] if len(claim) < 400 else [])
    pos = S.search(qs, ex["lean_names"], k=k, arxiv=arxiv)
    neg = S.search(ex["negation_queries"] or [ex["negation"]], k=8) if (ex["negation_queries"] or ex["negation"]) else []
    seen = {(g["rep"]["source"], g["rep"]["fullname"]) for g in pos}; groups = list(pos)
    for g in neg:
        if (g["rep"]["source"], g["rep"]["fullname"]) not in seen: groups.append(g); seen.add((g["rep"]["source"], g["rep"]["fullname"]))
    t["retrieve"] = time.time() - t1; log(f"retrieved {len(groups)} candidate groups ({sum(len(g['dups']) for g in groups)} duplicates collapsed)")
    t2 = time.time(); J = {}
    for s in range(0, len(groups), 7):
        J.update(judge_batch(claim, ex, groups[s:s + 7], s + 1))
    t["judge"] = time.time() - t2
    for i, g in enumerate(groups, 1): g["j"] = J.get(i, {"relation": "different", "confidence": "low", "reason": "(no judgement returned)"})
    acc = [g for g in groups if g["j"]["relation"] in ACCEPT + ("negation",)]
    checkable = lambda g: g["rep"]["source"] in ("Mathlib", "Batteries", "PaperLib") or g["rep"]["source"].startswith("paper ")
    acc.sort(key=lambda g: (-CONF.get(g["j"]["confidence"], 0), not checkable(g), g["rep"]["mega"] or g["rep"]["mega_cor"], g["j"]["relation"] != "exact", -g["score"]))
    t3 = time.time(); confirmed = []; pro, negs = [], []; tax = 0.0
    for g in acc[:6]:
        c = confirm(claim, ex, g); g["j1"] = g["j"]; g["j"] = c
        log(f"confirm {g['rep']['fullname']}: first={g['j1']['relation']} -> {c['relation']} ({c['confidence']})")
        if not (c["relation"] in ACCEPT + ("negation",) and c["confidence"] != "low"): continue
        confirmed.append(g); ta = time.time()
        h, a, tried = best_axioms(S, g); g["ax_tried"] = [(x["fullname"], y["status"]) for x, y in tried]; tax += time.time() - ta
        (negs if c["relation"] == "negation" else pro).append(ev(g, c, a, h))
        log(f"  axioms of {h['fullname']}: {a['status']}")
        if a["status"] == "standard" and c["confidence"] == "high": break  # decisive evidence: stop early
    t["confirm"] = time.time() - t3 - tax; t["axioms"] = tax
    rank = lambda e: (-CONF.get(e["confidence"], 0), e["relation"] != "exact")
    std = sorted([e for e in pro if e["axioms"]["status"] == "standard"], key=rank)
    cond = sorted([e for e in pro if e["axioms"]["status"] in ("megatheorem", "other", "unchecked")], key=rank)
    nstd = sorted([e for e in negs if e["axioms"]["status"] == "standard"], key=rank)
    stated_only = [e for e in pro + negs if e["axioms"]["status"] in ("sorry", "error")]
    warn = []
    if nstd and (std or cond): warn.append("CONFLICT: both a proof and a disproof matched; check the statements by hand.")
    if std and (not nstd or CONF[std[0]["confidence"]] >= CONF[nstd[0]["confidence"]]):
        verdict, evid = "PROVED", std
        why = f"{std[0]['source']} declaration {std[0]['name']} ({std[0]['relation']} match) uses only the standard axioms."
        if std[0]["source"].startswith("paper "): why += " (paper-level: the paper's formalization.yaml declares only standard axioms; not re-checked by Lean here)"
    elif nstd:
        verdict, evid = "FALSE", nstd; why = f"{nstd[0]['source']} declaration {nstd[0]['name']} proves the negation with standard axioms only."
    elif cond:
        verdict, evid = "CONDITIONAL", cond; e = cond[0]; a = e["axioms"]
        why = (f"matched by {e['name']}, which depends on unproved megatheorem(s): {', '.join(a['megatheorems'])}" if a["status"] == "megatheorem" else
               f"matched by {e['name']}, which depends on non-standard axioms {a['other']}" if a["status"] == "other" else
               f"matched only in {e['source']} ({e['name']}), a repo not built here, so its axioms are unverified ({a['checked']}).")
    else:
        verdict, evid = "UNKNOWN", stated_only
        why = ("closest formal statements are stated but not proved (sorry) or could not be checked: " + ", ".join(e["name"] for e in stated_only)) if stated_only else "no faithful match found among the candidates."
    near = [ev(g, g["j"]) for g in groups if g not in confirmed]
    near.sort(key=lambda e: ({"exact": 0, "stronger": 1, "negation": 2, "weaker": 3, "different": 4}.get(e["relation"], 5), -CONF.get(e["confidence"], 0)))
    t["total"] = time.time() - T
    return {"claim": claim, "verdict": verdict, "why": why, "warnings": warn, "evidence": evid, "rejected_candidates": near[:6],
            "expansion": ex, "n_candidates": len(groups), "timing_s": {k2: round(v, 1) for k2, v in t.items()},
            "llm": {k2: round(llm.STATS[k2] - st0[k2], 1) for k2 in st0}, "model": llm.JUDGE}
def to_md(r):
    o = [f"## Verdict: **{r['verdict']}**", f"Claim: {r['claim']}", f"Why: {r['why']}"] + [f"WARNING: {w}" for w in r["warnings"]]
    def block(e, label):
        a = e.get("axioms") or {}
        axs = ", ".join(a.get("axioms", [])) or ("none" if a.get("status") == "standard" else "-")
        s = [f"### {label}: `{e['name']}`", f"- source: {e['source']}  file: `{e['file']}`" + (f"  module: `{e['module']}`" if e["module"] else ""),
             f"- link: {e['url'] or 'n/a'}", f"- match: **{e['relation']}**, confidence {e['confidence']}: {e['reason']}"]
        if e.get("paper_title"): s.append(f"- paper: {e['paper_title']}")
        if a: s.append(f"- axioms ({a.get('checked', '')}): {a.get('status')} [{axs}]" + (f"; megatheorems: {', '.join(a['megatheorems'])}" if a.get("megatheorems") else ""))
        if e["duplicates"]: s.append(f"- near-duplicates collapsed: {', '.join(e['duplicates'][:6])}" + (" ..." if len(e["duplicates"]) > 6 else ""))
        s.append("```lean\n" + e["statement"][:900] + "\n```"); return "\n".join(s)
    for e in r["evidence"][:3]: o.append(block(e, "Evidence"))
    if r["rejected_candidates"]:
        o.append("### Closest rejected candidates")
        for e in r["rejected_candidates"][:5]:
            o.append(f"- `{e['name']}` ({e['source']}, {e['url'] or e['file']}): {e['relation']} ({e['confidence']}): {e['reason']}\n  `{body(e['statement'])[:220]}`")
    if r.get("formal"):
        import formalize; o.append("\n".join(formalize.summary_lines(r["formal"])))
    tm = r["timing_s"]; o.append(f"\n_{r['n_candidates']} candidate groups; time {tm.get('total')} s (expand {tm.get('expand')}, retrieve {tm.get('retrieve')}, judge {tm.get('judge')}, confirm {tm.get('confirm')}, axioms {tm.get('axioms')}); model {r['model']}_")
    return "\n\n".join(o)
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("claim", nargs="?"); ap.add_argument("--arxiv"); ap.add_argument("--title")
    ap.add_argument("--lookup", action="store_true", help="fast lookup mode: ranked matches with axiom status, no LLM judge (see lookup.py)")
    ap.add_argument("--paper", metavar="ID_OR_TITLE", help="arXiv paper search: formalization, main theorems, megatheorem dependencies (see paper.py)")
    import lookup as _lk, paper as _pp; _lk.add_args(ap); _pp.add_args(ap)
    ap.add_argument("--formalize", action="store_true", help="also translate the claim into Lean and try type search / exact? / a quick Goedel proof (see formalize.py)")
    ap.add_argument("--prove-secs", type=float, default=360, help="Goedel budget for --formalize (seconds; 0 = no prover)")
    ap.add_argument("--json", nargs="?", const="-", help="write JSON to this file; bare --json (or -) prints JSON on stdout"); ap.add_argument("--md"); ap.add_argument("--no-emb", action="store_true"); ap.add_argument("-q", action="store_true")
    a = ap.parse_args()
    if a.paper:
        return _pp.run_cli(a, a.paper)
    if not a.claim: ap.error("give a claim (or --paper ID_OR_TITLE)")
    if a.lookup:
        _lk.run_cli(a, a.claim)
        if a.formalize:   # lookup + formal step (translation, type search, exact?, optional Goedel), no judge
            import formalize
            fz = formalize.run(a.claim, S=Searcher(use_emb=not a.no_emb), prove_secs=a.prove_secs, log=(lambda *x: None) if a.q else (lambda *x: print("..", *x, file=sys.stderr)))
            print("\n" + "\n".join(formalize.summary_lines(fz)))
        return
    from search import ollama_up
    from config import OLL
    if not ollama_up():
        sys.exit(f"error: the verdict judge needs an Ollama server, but none answers at {OLL}. Set OLLAMA_URL (see README Troubleshooting), "
                 "or use --lookup (keyword search, no LLM; add --no-emb to skip embeddings too).")
    lg = (lambda *x: None) if a.q else (lambda *x: print("..", *x, file=sys.stderr)); S = Searcher(use_emb=not a.no_emb)
    r = run(a.claim, a.arxiv, a.title, use_emb=not a.no_emb, log=lg, S=S)
    if a.formalize:
        import formalize
        r = formalize.merge(r, formalize.run_with_base(a.claim, r, S, prove_secs=a.prove_secs, log=lg))
    if a.json == "-": print(json.dumps(r, indent=1, ensure_ascii=False))
    else:
        md = to_md(r); print(md)
        if a.json: json.dump(r, open(a.json, "w"), indent=1, ensure_ascii=False)
    if a.md: open(a.md, "w").write(to_md(r))
if __name__ == "__main__": main()
