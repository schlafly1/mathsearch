#!/usr/bin/env python3
"""Build paperidx.sqlite (used by `paper.py` / `verdict.py --paper`). Cheap: ~30 MB of downloads, a few minutes, no Lean.
  1. tree-only clones (git --filter=blob:none, sparse) of google-deepmind/formal-papers-<year> into $PAPERS_HOME/fp-<year>, plus the ~13k small
     formalization.yaml files (title, authors, arXiv id/category, declared axioms and sorry count per paper). Lean sources are NOT downloaded here;
     paper.py fetches a single paper's directory on demand.
  2. dependency edges between PaperLib megatheorems / megatheorem corollaries (scanned from $PAPERLIB_HOME/fp sources): table dep(src, dst).
Tables: paper(id, repo, year, dir, title, authors, cats, submitted, axioms, sorry_count, nlean, source), paper_fts(title, authors), dep(src, dst), meta(k, v)."""
import os, re, sqlite3, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from config import PAPERS_HOME, PAPERIDX, PAPER_YEARS, PLDB, PAPERLIB_HOME
import megadeps

def git(repo, *a, check=True):
    r = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)
    if check and r.returncode: raise RuntimeError(f"git {' '.join(a)} failed in {repo}: {r.stderr.strip()[-300:]}")
    return r.stdout

def ensure_clone(year, update=False):
    d = os.path.join(PAPERS_HOME, f"fp-{year}")
    url = f"https://github.com/google-deepmind/formal-papers-{year}"
    if not os.path.isdir(os.path.join(d, ".git")):
        os.makedirs(PAPERS_HOME, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", url, d], check=True)
    elif update:
        git(d, "fetch", "-q", "--depth", "1", "origin"); git(d, "reset", "-q", "--soft", "FETCH_HEAD")
    git(d, "sparse-checkout", "init", "--no-cone", check=False)
    git(d, "sparse-checkout", "add", "/arxiv/*/formalization.yaml", "/other/*/formalization.yaml", check=False)
    git(d, "checkout", "-q", "HEAD")
    return d

def unq(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        s = s[1:-1].replace('\\\\', '\x00').replace('\\"', '"').replace('\x00', '\\')
    return s

def parse_yaml(text):
    """just the fields we need (no PyYAML dependency)"""
    o = {"title": "", "authors": [], "arxiv": "", "cats": [], "submitted": "", "axioms": [], "sorry": None, "desc": ""}
    m = re.search(r"^\s*description:\s*(.+)$", text, re.M)
    if m: o["desc"] = unq(m.group(1))
    src = text.split("\nsources:", 1)[1].split("\nclassification:", 1)[0].split("\nrelated_formalizations:", 1)[0] if "\nsources:" in text else ""
    m = re.search(r"title:\s*(.+)", src)
    if m: o["title"] = unq(m.group(1))
    am = re.search(r"authors:\s*\n((?:\s+-\s*.+\n)+)", src)
    if am: o["authors"] = [unq(x.split("-", 1)[1]) for x in am.group(1).strip().split("\n")]
    m = re.search(r"^\s*arxiv:\s*\"?([^\"\n]+)\"?\s*$", src, re.M)
    if m: o["arxiv"] = m.group(1).strip()
    m = re.search(r"submitted_date:\s*\"?([\d-]+)", src)
    if m: o["submitted"] = m.group(1)
    cm = re.search(r"classification:\s*\n\s+arxiv:\s*\n((?:\s+-\s*.+\n)+)", text)
    if cm: o["cats"] = [unq(x.split("-", 1)[1]) for x in cm.group(1).strip().split("\n")]
    sm = re.search(r"\nstatus:\s*\n(.*)", text, re.S)
    if sm:
        st = sm.group(1)
        am = re.search(r"axioms:\s*\n((?:\s+-\s*.+\n?)+)", st)
        if am: o["axioms"] = [unq(x.split("-", 1)[1]) for x in am.group(1).strip().split("\n")]
        m = re.search(r"sorry_count:\s*(\d+)", st)
        if m: o["sorry"] = int(m.group(1))
    return o

def build_catalog(db, update=False):
    db.executescript("drop table if exists paper; drop table if exists paper_fts;"
                     "create table paper(id integer primary key, pid, repo, year, dir, title, authors, cats, submitted, axioms, sorry_count, nlean int, source);"
                     "create virtual table paper_fts using fts5(title, authors, pid, tokenize='unicode61');")
    n = 0
    for y in PAPER_YEARS:
        t = time.time(); d = ensure_clone(y, update)
        sha = git(d, "rev-parse", "HEAD").strip()
        db.execute("insert or replace into meta values(?,?)", (f"sha-{y}", sha))
        nl = {}
        for l in git(d, "ls-tree", "-r", "--name-only", "HEAD").split("\n"):   # names only: does not download blobs
            if l.endswith(".lean"):
                k = "/".join(l.split("/")[:2]); nl[k] = nl.get(k, 0) + 1
        for k, nlean in sorted(nl.items()):
            yf = os.path.join(d, k, "formalization.yaml")
            if not os.path.isfile(yf): continue
            o = parse_yaml(open(yf, encoding="utf-8", errors="replace").read())
            src, name = k.split("/")
            pid = o["arxiv"] or (name if src == "arxiv" else name)
            title = o["title"] or re.sub(r'^Lean 4 formalization of "?', "", o["desc"])[:200]
            db.execute("insert into paper(pid, repo, year, dir, title, authors, cats, submitted, axioms, sorry_count, nlean, source) values(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (pid, f"formal-papers-{y}", y, k, title, "; ".join(o["authors"]), ",".join(o["cats"]), o["submitted"], ",".join(o["axioms"]), o["sorry"], nlean, src))
            n += 1
        print(f"  formal-papers-{y}: {len(nl)} paper dirs ({time.time() - t:.0f} s, HEAD {sha[:9]})", flush=True)
    db.execute("insert into paper_fts(rowid, title, authors, pid) select id, title, authors, pid from paper")
    for i, t, au in db.execute("select id, title, authors from paper").fetchall():
        db.execute("update paper_fts set title=?, authors=? where rowid=?", (megadeps.norm_title(t), megadeps.norm_title(au), i))
    db.execute("create index if not exists paper_pid on paper(pid)")
    return n

def build_deps(db):
    """edges src -> dst between PaperLib megatheorems/corollaries, from textual identifier references in each declaration (visible modules only)"""
    pl = sqlite3.connect(f"file:{PLDB}?mode=ro", uri=True)
    R = megadeps.Resolver(pl)
    root = os.path.join(PAPERLIB_HOME, "fp")
    if not os.path.isdir(root): root = os.path.join(PAPERLIB_HOME, "proj")
    paths = {}
    for fn, (mod, mega, cor, line, path) in R.decl.items(): paths.setdefault(path, []).append(fn)
    db.executescript("drop table if exists dep; create table dep(src, dst); drop table if exists mdecl; drop table if exists pimp;"
                     "create table mdecl(fullname, module, mega int, cor int, line int, path); create table pimp(module, dep);")
    db.executemany("insert into mdecl values(?,?,?,?,?,?)", [(fn, v[0], v[1], v[2], v[3], v[4]) for fn, v in R.decl.items()])
    db.executemany("insert into pimp values(?,?)", pl.execute("select module, dep from imp where dep like 'PaperLib.%'").fetchall())
    db.execute("create index pimp_m on pimp(module)")
    ne = 0; t = time.time()
    for k, (path, fns) in enumerate(sorted(paths.items())):
        try: text = open(os.path.join(root, path), encoding="utf-8").read()
        except OSError: continue
        mod = megadeps.module_of(path); vis = R.closure_of(mod)
        want = set(fns); seen = set()
        for d in megadeps.parse_decls(text):
            if d["fullname"] in want and d["fullname"] not in seen:
                seen.add(d["fullname"])
                for dst in R.refs(d["body"].split(":=", 1)[-1] if ":=" in d["body"] else d["body"], vis, d["ns"], self_name=d["fullname"]):
                    db.execute("insert into dep values(?,?)", (d["fullname"], dst)); ne += 1
        if k % 100 == 0: print(f"  {k}/{len(paths)} files, {ne} edges, {time.time() - t:.0f} s", flush=True)
    db.execute("create index dep_src on dep(src)")
    return ne

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--update", action="store_true", help="re-fetch the repo trees"); ap.add_argument("--skip-deps", action="store_true"); ap.add_argument("--skip-catalog", action="store_true")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(PAPERIDX), exist_ok=True)
    db = sqlite3.connect(PAPERIDX); db.execute("create table if not exists meta(k primary key, v)")
    if not a.skip_catalog:
        print("paper catalog ..."); n = build_catalog(db, a.update); db.commit(); print(f"  {n} papers")
    if not a.skip_deps:
        print("megatheorem dependency edges ..."); ne = build_deps(db); db.commit(); print(f"  {ne} edges")
    db.commit(); print("done:", PAPERIDX)
