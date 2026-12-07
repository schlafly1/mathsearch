"""Build a decls.sqlite (Mathlib, optionally Batteries and other repos) from Lean source trees.
This is a source-level parse (no elaboration), same schema as the autoagent index.

  python3 scripts/build_mathlib_decls.py \\
      --mathlib $PAPERLIB_PROJ/.lake/packages/mathlib/Mathlib \\
      [--batteries $PAPERLIB_PROJ/.lake/packages/batteries/Batteries] \\
      [--repo NAME=/path/to/checkout]... \\
      [--out $DECLS_SQLITE]

Default --out is DECLS_SQLITE from config.py (often verdict/data/decls.sqlite).
"""
import argparse, os, sys, sqlite3, re
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import leanparse
from config import DECLS, PAPERLIB_PROJ

EXCL = re.compile(r"(^|/)(\.lake|lake-packages|build|\.git|node_modules|Generated|[^/]*Test[s]?|blueprint[^/]*|docs?|scripts?)(/|$)")

def files(root):
    out = []
    for dp, dn, fs in os.walk(root):
        dn[:] = [d for d in dn if not EXCL.search(d + "/")]
        for f in fs:
            if f.endswith(".lean"): out.append(os.path.join(dp, f))
    return out

def work(a):
    src, repo, root, path = a
    rel = os.path.relpath(path, root)
    recs = leanparse.analyze_path(path)
    return [(src, repo, rel, r["line"], r["name"], r["fullname"], r["kw"], r["sorry"], r["ntok"], r["l1"], r["l2"], r["stmt"], r["proof"], r["nprooftok"]) for r in recs]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mathlib", help="path to the Mathlib/ directory (the folder that contains Init.lean's sibling Algebra/, ...)")
    ap.add_argument("--batteries")
    ap.add_argument("--repo", action="append", default=[], help="NAME=/path/to/checkout (repeatable)")
    ap.add_argument("--out", default=DECLS)
    ap.add_argument("--jobs", type=int, default=max(1, os.cpu_count() or 2))
    a = ap.parse_args()
    if not a.mathlib:
        cand = os.path.join(PAPERLIB_PROJ, ".lake", "packages", "mathlib", "Mathlib")
        if os.path.isdir(cand): a.mathlib = cand
        else: sys.exit("pass --mathlib /path/to/Mathlib (or set up the PaperLib Lake project first)")
    tasks = []
    for p in files(a.mathlib): tasks.append(("ref", "Mathlib", a.mathlib, p))
    if a.batteries:
        for p in files(a.batteries): tasks.append(("ref", "Batteries", a.batteries, p))
    for spec in a.repo:
        if "=" not in spec: sys.exit(f"--repo expects NAME=/path, got {spec}")
        name, root = spec.split("=", 1)
        for p in files(root): tasks.append(("repo", name, root, p))
    print(len(tasks), "files", flush=True)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    if os.path.exists(a.out): os.remove(a.out)
    con = sqlite3.connect(a.out)
    con.execute("CREATE TABLE decl(id INTEGER PRIMARY KEY, src, repo, path, line, name, fullname, kw, sorry, ntok, l1, l2, stmt, proof, nprooftok)")
    n = 0
    with Pool(a.jobs) as pool:
        for i, recs in enumerate(pool.imap_unordered(work, tasks, chunksize=8)):
            con.executemany("INSERT INTO decl(src,repo,path,line,name,fullname,kw,sorry,ntok,l1,l2,stmt,proof,nprooftok) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", recs)
            n += len(recs)
            if i % 2000 == 0: print(i, n, flush=True)
    con.execute("CREATE INDEX i1 ON decl(l1)"); con.execute("CREATE INDEX i2 ON decl(l2)"); con.commit()
    print("done", n, "->", a.out)

if __name__ == "__main__":
    main()
