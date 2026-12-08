"""Before/after table for --formalize: python3 fz_summarize.py [runs_base] [runs_fzm]  -> results/formalize_before_after.md"""
import json, os, sys, statistics as st

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__)); T = json.load(open(os.path.join(HERE, "testset.json")))
    B, F = (sys.argv[1:3] + ["runs_base", "runs_fzm"][len(sys.argv[1:3]):])
    rows = []
    for t in T:
        fb, ff = os.path.join(HERE, B, t["id"] + ".json"), os.path.join(HERE, F, t["id"] + ".json")
        if not (os.path.exists(fb) and os.path.exists(ff)): continue
        b, f = json.load(open(fb)), json.load(open(ff)); fz = f["formal"]
        ok = lambda v: (v == t["expected"], v == t["expected"] or v in t.get("also_ok", []))
        C = fz["candidates"]
        pr = "; ".join(f"{p['goal'][:3]}:{p['method']}{'(' + p['using'] + ')' if p.get('using') else ''}/{p['axioms']['status']}" for p in fz["proofs"])
        rows.append({"id": t["id"], "cls": t["cls"], "exp": t["expected"], "before": b["verdict"], "after": f["verdict"], "formal": fz["formal_verdict"] or "-",
                     "b_ok": ok(b["verdict"]), "a_ok": ok(f["verdict"]), "ncand": len(C), "nmatch": sum(c["fidelity"] == "match" for c in C),
                     "fid": [c["fidelity"] for c in C], "proofs": pr, "tb": b["timing_s"]["total"], "tf": fz["timing_s"]["total"], "tm": fz["timing_s"]})
    o = ["| class | n | correct before | correct after | acceptable before | acceptable after |", "|---|---|---|---|---|---|"]
    for c in ["paperlib_proved", "conditional", "mathlib", "false", "unknown", "trap"] + ["all"]:
        R = [r for r in rows if c == "all" or r["cls"] == c]
        if R: o.append(f"| {c} | {len(R)} | {sum(r['b_ok'][0] for r in R)} | {sum(r['a_ok'][0] for r in R)} | {sum(r['b_ok'][1] for r in R)} | {sum(r['a_ok'][1] for r in R)} |")
    o += ["", "| id | expected | judge only | with --formalize | formal result | candidates (fidelity) | formal proofs | s judge | s formalize |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        m = lambda okk: "" if okk[0] else (" (ok)" if okk[1] else " ✗")
        o.append(f"| {r['id']} | {r['exp']} | {r['before']}{m(r['b_ok'])} | {r['after']}{m(r['a_ok'])} | {r['formal']} | {r['ncand']} ({','.join(x[0] for x in r['fid'])}) | {r['proofs'] or '-'} | {r['tb']:.0f} | {r['tf']:.0f} |")
    if rows:
        nc = sum(r["ncand"] for r in rows); nm = sum(r["nmatch"] for r in rows)
        o.append(f"\nTranslation: {sum(r['ncand'] > 0 for r in rows)}/{len(rows)} claims got at least one elaborating candidate; "
                 f"{sum(r['nmatch'] > 0 for r in rows)}/{len(rows)} got at least one candidate whose back-translation was judged a match; {nm}/{nc} candidates judged match.")
        for k in ("translate", "fidelity", "type_search", "prove", "total"):
            v = [r["tm"].get(k, 0) for r in rows]; o.append(f"- formalize {k}: median {st.median(v):.0f} s, mean {st.mean(v):.0f} s, max {max(v):.0f} s")
        tb = [r["tb"] for r in rows]; ta = [r["tb"] + r["tf"] for r in rows]
        o.append(f"- judge only: median {st.median(tb):.0f} s/claim; judge + formalize: median {st.median(ta):.0f} s/claim (mean {st.mean(ta):.0f} s)")
    (os.makedirs(os.path.join(HERE, "results"), exist_ok=True), open(os.path.join(HERE, "results", "formalize_before_after.md"), "w"))[1].write("\n".join(o) + "\n"); print("\n".join(o))
