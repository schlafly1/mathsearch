"""Test driver for the --formalize step: for each claim in testset.json, take the judge-only run in runs_base/<id>.json
(produced by `run_tests.py --out=runs_base`), run formalize.run_with_base on it, and write the merged result to
runs_fzm/<id>.json/.md (the same merge that `verdict.py --formalize` does). Resumable; waits for base runs that are not done yet.
  python3 fz_tests.py [--base=runs_base] [--out=runs_fzm] [--prove-secs=360] [--redo] [ids...]"""
import json, sys, os, time, traceback

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
    import verdict, formalize
    from search import Searcher
    arg = lambda k, d: next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{k}=")), d)
    BASE, OUT, PS = arg("base", "runs_base"), arg("out", "runs_fzm"), float(arg("prove-secs", "360"))
    T = json.load(open(os.path.join(HERE, "testset.json"))); redo = "--redo" in sys.argv
    ids = [a for a in sys.argv[1:] if not a.startswith("--")]
    S = Searcher(); os.makedirs(os.path.join(HERE, OUT), exist_ok=True)
    for t in T:
        if ids and t["id"] not in ids: continue
        out = os.path.join(HERE, OUT, t["id"] + ".json"); bf = os.path.join(HERE, BASE, t["id"] + ".json")
        if os.path.exists(out) and not redo: continue
        while not os.path.exists(bf): time.sleep(30)
        base = json.load(open(bf))
        print(time.strftime("%H:%M:%S"), t["id"], t["claim"][:80], f"(judge: {base['verdict']})", flush=True)
        try:
            fz = formalize.run_with_base(t["claim"], base, S, prove_secs=PS, log=lambda *x: print("   ..", *x, flush=True))
            r = formalize.merge(base, fz); r["test"] = t
            json.dump(r, open(out, "w"), indent=1, ensure_ascii=False); open(out[:-5] + ".md", "w").write(verdict.to_md(r))
            print(f"   => {r['verdict']} (judge {base['verdict']}, formal {fz['formal_verdict']}, expected {t['expected']}) formalize {fz['timing_s']['total']} s", flush=True)
        except Exception:
            traceback.print_exc()
    print("ALL_DONE", flush=True)
