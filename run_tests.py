"""Run verdict.py on testset.json (resumable: skips ids with runs/<id>.json). python3 run_tests.py [--redo] [ids...]"""
import json, sys, os, time, traceback

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
    import verdict
    from search import Searcher
    T = json.load(open(os.path.join(HERE, "testset.json"))); redo = "--redo" in sys.argv
    OUT = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--out=")), "runs/judge")
    ids = [a for a in sys.argv[1:] if not a.startswith("--")]
    S = Searcher()
    for t in T:
        if ids and t["id"] not in ids: continue
        os.makedirs(os.path.join(HERE, OUT), exist_ok=True); out = os.path.join(HERE, OUT, t["id"] + ".json")
        if os.path.exists(out) and not redo: continue
        print(time.strftime("%H:%M:%S"), t["id"], t["claim"][:80], flush=True)
        try:
            r = verdict.run(t["claim"], S=S, log=lambda *x: print("   ..", *x, flush=True))
            r["test"] = t; json.dump(r, open(out, "w"), indent=1, ensure_ascii=False)
            open(out[:-5] + ".md", "w").write(verdict.to_md(r))
            print(f"   => {r['verdict']} (expected {t['expected']}) {r['timing_s']['total']} s", flush=True)
        except Exception:
            traceback.print_exc()
    print("ALL_DONE", flush=True)
