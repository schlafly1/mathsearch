#!/usr/bin/env python3
"""Fast lookup (no LLM judge): hybrid retrieval over PaperLib + Mathlib (+ other indexed repos), ranked, with statement, docstring,
GitHub link at the pinned commit and axiom status.
  python3 lookup.py "claim or keywords" [-n 10] [--check-axioms] [--top-k 3] [--json] [--no-emb] [--full]
(also: python3 verdict.py --lookup "claim" ...)
Uses the same retrieval as verdict.py (FTS5 BM25 + nomic-embed-text embeddings when the indexes and Ollama are available), but never calls
the judge model. Axiom status comes from the index (megatheorem / megatheorem corollary / sorry) without running Lean; with --check-axioms
the top K hits are checked with `#print axioms` (axioms.py; PaperLib modules are fetched/built lazily the first time)."""
import argparse, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import search
from search import Searcher, body

def index_status(h):
    """axiom status that can be read from the index alone"""
    if search.is_paper(h["source"]):
        st, note, _ = search.paper_axiom_status(h)
        return {"standard": "standard axioms (paper-level, from formalization.yaml)", "megatheorem": "depends on megatheorem (" + note + ")",
                "sorry": "sorry", "unchecked": "not verified (" + note + ")"}[st]
    if h["mega"]: return "megatheorem"
    if h["mega_cor"]: return "megatheorem corollary"
    if h.get("sorry"): return "sorry"
    return "not checked"

def snippet(h, n=300):
    d = " ".join((h.get("doc") or "").split())
    d = re.sub(r"\s+", " ", d)
    return d if len(d) <= n else d[: n - 1].rsplit(" ", 1)[0] + "…"

def _split_concl(s):
    """index of the top-level ':' that separates binders from the conclusion (not ':=' and not inside brackets); -1 if none"""
    d = 0
    for i, c in enumerate(s):
        if c in "([{⦃⟨": d += 1
        elif c in ")]}⦄⟩": d -= 1
        elif c == ":" and d == 0 and s[i + 1: i + 2] != "=": return i
    return -1

def clip(s, n):
    """truncate a statement to ~n chars, keeping the conclusion (after the top-level ':') and eliding the middle of long binder lists"""
    s = " ".join((s or "").split())
    if len(s) <= n: return s
    i = _split_concl(s)
    if i < 0: return s[: n - 2].rsplit(" ", 1)[0] + " …"
    binders, concl = s[:i].rstrip(), s[i:]
    cl = min(len(concl), max(n // 2, n - len(binders)))
    c = concl if len(concl) <= cl else concl[: cl - 2].rsplit(" ", 1)[0] + " …"
    bl = n - len(c) - 3
    if len(binders) > bl: binders = binders[: max(bl, 20) - 2].rsplit(" ", 1)[0] + " …"
    return binders + " " + c

def diversify(groups, n):
    """top n of the fused ranking, but with at least n//4 hits (min 1) from each of PaperLib, the paper repos and Mathlib/other repos when the candidate pool has them
    (the fused ranking is dominated by PaperLib's docstring matches; a mathematician usually wants to see the Mathlib statement and the paper theorem too)"""
    cls = lambda g: "PaperLib" if g["rep"]["source"] == "PaperLib" else ("paper" if search.is_paper(g["rep"]["source"]) else "other")
    chosen = list(range(min(n, len(groups)))); quota = max(1, n // 4)
    for want in ("PaperLib", "other", "paper"):
        while sum(1 for i in chosen if cls(groups[i]) == want) < quota:
            add = next((i for i in range(len(groups)) if i not in chosen and cls(groups[i]) == want), None)
            drop = next((i for i in reversed(chosen) if cls(groups[i]) != want and sum(1 for j in chosen if cls(groups[j]) == cls(groups[i])) > quota), None)
            if add is None or drop is None: break
            chosen.remove(drop); chosen.append(add)
    return [groups[i] for i in sorted(chosen)]

def lookup(query, n=10, check_axioms=False, top_k=3, use_emb=True, stmt_chars=400, S=None):
    t0 = time.time()
    if use_emb:
        import threading, numpy as np
        if os.environ.get("VERDICT_EMB_F16") != "1": search.EMB_DTYPE = np.float32
        threading.Thread(target=search.emb_sets, daemon=True).start()   # load the embedding matrices while the query is being embedded
    S = S or Searcher(use_emb=use_emb); t_init = time.time() - t0
    t1 = time.time(); groups = S.search([query], k=max(3 * n, 20))
    # exercises / unfinished proofs (sorry) are shown but ranked after everything else (stable sort keeps the fused ranking otherwise)
    groups = diversify(sorted(groups, key=lambda g: bool(g["rep"].get("sorry"))), n); t_search = time.time() - t1
    t2 = time.time(); res = []
    for rank, g in enumerate(groups[:n], 1):
        h = g["rep"]
        src = h["source"] if h["source"] != "PaperLib" else "PaperLib"
        m = re.search(r"arxiv[_/](\d{4})[_.](\d{4,5})", (h.get("module") or "") + (h.get("path") or ""))
        r = {"rank": rank, "name": h["fullname"], "source": src, "kind": h["kind"], "module": h["module"],
             "file": f"{h['path']}:{h['line']}", "url": h["url"], "statement": clip(body(h["stmt"]) if h["stmt"] else "", stmt_chars),
             "docstring": snippet(h), "axiom_status": index_status(h), "axioms": None,
             "duplicates": [f"{d['source']}:{d['fullname']}" for d in g["dups"]][:6], "score": g["score"]}
        if m: r["paper"] = f"{m.group(1)}.{m.group(2)}"
        if h.get("paper"):
            r["paper"] = h["paper"]["pid"]; r["paper_title"] = h["paper"].get("title", "")
            if h.get("megas"): r["depends_on_megatheorems"] = h["megas"]
        res.append(r)
    if check_axioms:
        import axioms
        for r, g in zip(res[:top_k], groups[:top_k]):
            a = axioms.check(g["rep"])
            r["axioms"] = a
            if a["status"] == "standard": r["axiom_status"] = "standard axioms only"
            elif a["status"] == "unchecked": r["axiom_status"] = "not checked (" + (a.get("checked") or "repo not built here") + ")"
            elif a["status"] == "sorry" and g["rep"]["source"] not in ("PaperLib", "Mathlib", "Batteries"): r["axiom_status"] = "sorry (own proof)"
            elif search.is_paper(g["rep"]["source"]) and a["status"] == "standard": r["axiom_status"] = "standard axioms only (" + a["checked"] + ")"
            elif a["status"] in ("megatheorem", "sorry", "other"):
                bad = (a.get("megatheorems") and [m + ".megatheoremAx" for m in a["megatheorems"]] or []) + a.get("other", [])
                r["axiom_status"] = "non-standard axioms: " + ", ".join(bad or a.get("axioms", []))
            else: r["axiom_status"] = f"unchecked ({a['status']}: {(a.get('note') or '')[:80]})"
    return {"query": query, "results": res,
            "timing_s": {"init": round(t_init, 2), "search": round(t_search, 2), "format+axioms": round(time.time() - t2, 2), "total": round(time.time() - t0, 2)},
            "embeddings": bool(use_emb), "axioms_checked": min(top_k, len(res)) if check_axioms else 0}

def to_text(r, full=False):
    o = [f"Lookup: {r['query']}", ""]
    for x in r["results"]:
        o.append(f"{x['rank']:>2}. {x['name']}   [{x['source']}] {x['kind']}")
        if x.get("paper_title"): o.append(f"    paper: arXiv:{x['paper']}  {x['paper_title'][:100]}")
        o.append(f"    axioms: {x['axiom_status']}")
        if x.get("depends_on_megatheorems"): o.append(f"    megatheorems: {', '.join(x['depends_on_megatheorems'][:5])}" + (" ..." if len(x["depends_on_megatheorems"]) > 5 else ""))
        o.append(f"    {x['statement']}")
        if x["docstring"]: o.append(f"    doc: {x['docstring']}")
        o.append(f"    link: {x['url'] or x['file']}")
        if x["duplicates"]: o.append(f"    same statement also: {', '.join(x['duplicates'][:4])}")
        o.append("")
    t = r["timing_s"]
    o.append(f"({len(r['results'])} results in {t['total']} s: init {t['init']}, search {t['search']}, axioms/format {t['format+axioms']}; "
             f"embeddings {'on' if r['embeddings'] else 'off'}; axioms Lean-checked for top {r['axioms_checked']})")
    return "\n".join(o)

def add_args(ap):
    ap.add_argument("-n", type=int, default=10, help="number of results (default 10)")
    ap.add_argument("--check-axioms", action="store_true", help="run #print axioms on the top K hits (needs Lean + PaperLib project; slow the first time)")
    ap.add_argument("--top-k", type=int, default=3, help="how many hits --check-axioms checks (default 3)")
    ap.add_argument("--stmt-chars", type=int, default=400)

def emit(a, r, text):
    """--json (bare or '-'): JSON on stdout; --json FILE: text on stdout and JSON in FILE"""
    j = getattr(a, "json", None)
    if j is True or j == "-": print(json.dumps(r, indent=1, ensure_ascii=False))
    else:
        print(text)
        if j: json.dump(r, open(j, "w"), indent=1, ensure_ascii=False)

def run_cli(a, query):
    r = lookup(query, n=a.n, check_axioms=a.check_axioms, top_k=a.top_k, use_emb=not a.no_emb, stmt_chars=a.stmt_chars)
    emit(a, r, to_text(r))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("query"); add_args(ap)
    ap.add_argument("--no-emb", action="store_true", help="FTS only (no Ollama call, no embedding indexes)")
    ap.add_argument("--json", nargs="?", const="-", help="print JSON on stdout (bare), or write it to FILE")
    a = ap.parse_args(); run_cli(a, a.query)
