#!/usr/bin/env python3
"""Recall check for --lookup with and without the paper repos: python3 eval_recall.py [claims.json] [-n 10] [--no-emb]
claims.json: [{"id", "claim", "expect": ["substring of a hit name or paper id", ...]}] (default: eval_claims.json). For each claim prints the best rank (1-based) of a
hit that matches an expectation, before (paper index off) and after (on), and the top source mix."""
import json, os, sys, time

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
    import lookup, search
    args = [a for a in sys.argv[1:] if not a.startswith("-")]; n = int(sys.argv[sys.argv.index("-n") + 1]) if "-n" in sys.argv else 10
    if "-n" in sys.argv and args and args[-1] == str(n): args.pop()
    emb = "--no-emb" not in sys.argv
    C = json.load(open(args[0] if args else os.path.join(HERE, "eval_claims.json")))
    S = search.Searcher(use_emb=emb); pap = S.pap
    def rank(res, exp):
        for r in res:
            key = (r["name"] + " " + r["source"] + " " + str(r.get("paper", ""))).lower()
            if any(e.lower() in key for e in exp): return r["rank"]
        return None
    rows = []
    for c in C:
        out = {}
        for label, p in (("before", None), ("after", pap)):
            S.pap = p; r = lookup.lookup(c["claim"], n=n, use_emb=emb, S=S)
            out[label] = rank(r["results"], c["expect"]) if c.get("expect") else None
            out[label + "_mix"] = "/".join(str(sum(1 for x in r["results"] if f(x["source"]))) for f in (lambda s: s == "PaperLib", lambda s: s.startswith("paper "), lambda s: s != "PaperLib" and not s.startswith("paper ")))
            out[label + "_top"] = r["results"][0]["name"] + " [" + r["results"][0]["source"] + "]"
        rows.append((c, out))
        print(f"{c['id']:4} before: {out['before'] or '-':>3}  after: {out['after'] or '-':>3}   mix(PaperLib/papers/other) {out['before_mix']} -> {out['after_mix']}   top1 after: {out['after_top']}", flush=True)
    hit = lambda k: sum(1 for c, o in rows if o[k])
    exp = [r for r in rows if r[0].get("expect")]
    print(f"\nclaims with an expected hit: {len(exp)}; found in top {n}: before {sum(1 for c, o in exp if o['before'])}, after {sum(1 for c, o in exp if o['after'])}")
    json.dump([{"id": c["id"], **o} for c, o in rows], open(os.path.join(HERE, "results", "recall_result.json"), "w"), indent=1)
