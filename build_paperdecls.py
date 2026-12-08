#!/usr/bin/env python3
"""Index the theorems of the formal-papers-2024/2025/2026 paper repos so that --lookup and verdict retrieval can find them.
  python3 build_paperdecls.py [--years 2024,2025,2026] [--fetch] [--limit N] [--no-deps]
Reads the paper catalog (paperidx.sqlite, built by build_paperidx.py) and each paper's Lean sources under $PAPERS_HOME/fp-<year>/<dir>/Papers
(--fetch downloads all of them first: blob-filtered sparse clones restricted to Papers/*.lean and README.md, see README for sizes).
Writes $VERDICT_DATA/papdecl.sqlite:
  pdecl(id, pid, repo, year, dir, fullname, kind, module, path, line, stmt, doc, sorry, megas, nmega, rank, hl)
      one row per public theorem/lemma; `megas` = comma-separated PaperLib megatheorems it textually depends on (same approximation as paper.py);
      `rank` = position among the paper's theorems (0 = most likely main result); `hl` = 1 if selected for embedding.
  pp(fullname, nametok, doc, stmt, title, pid UNINDEXED)   FTS5, rowid = pdecl.id
  pmeta(k, v)"""
import argparse, os, re, sqlite3, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from config import PAPERS_HOME, PAPERIDX, PAPER_YEARS, PAPDECL
import megadeps

HL_CAP = int(os.environ.get("PAPER_HL_CAP", "16"))   # max headline theorems per paper that get an embedding

def fetch(years):
    """make sure every paper's Papers/ directory and README.md are checked out (one batched blob fetch per repo)"""
    for y in years:
        d = os.path.join(PAPERS_HOME, f"fp-{y}")
        if not os.path.isdir(os.path.join(d, ".git")):
            import build_paperidx; build_paperidx.ensure_clone(y)
        t = time.time(); print(f"fetching formal-papers-{y} sources ...", flush=True)
        subprocess.run(["git", "-C", d, "sparse-checkout", "add", "/arxiv/*/Papers/", "/other/*/Papers/", "/arxiv/*/README.md", "/other/*/README.md"], check=False)
        r = subprocess.run(["git", "-C", d, "checkout", "-q", "HEAD"], capture_output=True, text=True)
        if r.returncode: print("  checkout failed:", r.stderr[-300:], flush=True)
        du = subprocess.run(["du", "-sh", d], capture_output=True, text=True).stdout.split()[0]
        print(f"  done in {time.time() - t:.0f} s, {du} on disk", flush=True)

_W = {}
def _init():
    idx = sqlite3.connect(f"file:{PAPERIDX}?mode=ro", uri=True)
    _W["R"] = megadeps.Resolver(None, idx)
    dep = {}
    for s, t in idx.execute("select src, dst from dep"): dep.setdefault(s, []).append(t)
    _W["dep"] = dep

def scan_paper(task):
    """-> (pid, dir, rows) for one paper; rows = dicts for pdecl"""
    p, d = task
    R, dep = _W["R"], _W["dep"]
    root = os.path.join(d, "Papers")
    if not os.path.isdir(root): return p, []
    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs if f.endswith(".lean"))
    readme = ""
    try: readme = open(os.path.join(d, "README.md"), encoding="utf-8", errors="replace").read()
    except OSError: pass
    decls = []; imps = set()
    for f in files:
        rel = os.path.relpath(f, d).replace(os.sep, "/"); mod = megadeps.module_of(rel)
        try: text = open(f, encoding="utf-8", errors="replace").read()
        except OSError: continue
        imps.update(megadeps.imports(text))
        try: ds = megadeps.parse_decls(text)
        except Exception: continue
        for x in ds: x["module"] = mod; x["path"] = rel; decls.append(x)
    vis = R.closure(imps)
    suffix = {}
    for i, x in enumerate(decls):
        parts = x["fullname"].split(".")
        for k in range(len(parts)): suffix.setdefault(".".join(parts[k:]), []).append(i)
    cache = {}
    def refs(i):
        if i in cache: return cache[i]
        x = decls[i]; loc = set(); text = x["body"]
        for t in set(megadeps.TOKEN.findall(text)):
            t = t.rstrip(".")
            c = suffix.get(t)
            if not c and x["ns"]:
                parts = x["ns"].split(".")
                for k in range(len(parts), 0, -1):
                    c = suffix.get(".".join(parts[:k]) + "." + t)
                    if c: break
            if c and len(c) <= 3: loc.update(j for j in c if j != i)
        cache[i] = (loc, R.refs(text, vis, x["ns"])); return cache[i]
    def megas_of(i):
        seen = set(); st = [i]; direct = set()
        while st:
            a = st.pop()
            if a in seen: continue
            seen.add(a); loc, pls = refs(a); direct |= pls; st.extend(loc)
        megas = set(); seen2 = set(); st = list(direct)
        while st:
            n = st.pop()
            if n in seen2: continue
            seen2.add(n); v = R.decl.get(n)
            if v and v[1]: megas.add(n)
            st.extend(dep.get(n, ()))
        return sorted(megas)
    thm = [i for i, x in enumerate(decls) if x["kind"] in ("theorem", "lemma") and not x["private"]]
    def score(i):
        x = decls[i]; base = os.path.basename(x["path"])[:-5]; short = x["name"].split(".")[-1]; s = 0
        if re.match(r"(?i)main", base): s += 4
        if x["doc"] and re.search(r"(?i)\bmain (theorem|result)", x["doc"]): s += 3
        if x["doc"]: s += 1
        if short and re.search(r"`[^`\n]*\b" + re.escape(short) + r"\b[^`\n]*`", readme): s += 2
        if re.search(r"witness|example|_def$|nonvacu", x["fullname"], re.I): s -= 3
        return (-s, x["path"], x["line"])
    ranked = sorted(thm, key=score); rows = []
    for r, i in enumerate(ranked):
        x = decls[i]; mg = megas_of(i)
        rows.append({"fullname": x["fullname"], "kind": x["kind"], "module": x["module"], "path": x["path"], "line": x["line"],
                     "stmt": x["stmt"][:1000], "doc": (x["doc"] or "")[:600], "sorry": int(bool(re.search(r"\bsorry\b", x["body"]))),
                     "megas": ",".join(mg), "rank": r})
    # headline selection: documented theorems and the top-ranked ones, at most HL_CAP per paper
    hl = [r for r in rows if r["doc"] or r["rank"] < 3][:HL_CAP]
    for r in hl: r["hl"] = 1
    for r in rows: r.setdefault("hl", 0)
    return p, rows

def ntok(n): return " ".join(re.split(r"[._]+|(?<=[a-z])(?=[A-Z])", n))

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--years", default=",".join(PAPER_YEARS)); ap.add_argument("--fetch", action="store_true", help="download the papers' Lean sources first")
    ap.add_argument("--limit", type=int, default=0, help="only the first N papers (testing)"); ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(); years = [y.strip() for y in a.years.split(",") if y.strip()]
    if a.fetch: fetch(years)
    idx = sqlite3.connect(f"file:{PAPERIDX}?mode=ro", uri=True)
    papers = idx.execute("select pid, repo, year, dir, title, axioms, sorry_count from paper where year in (%s) order by year, dir" % ",".join("?" * len(years)), years).fetchall()
    if a.limit: papers = papers[: a.limit]
    sha = dict(idx.execute("select k, v from meta"))
    tasks = [((pid, repo, year, dr, title), os.path.join(PAPERS_HOME, f"fp-{year}", dr)) for pid, repo, year, dr, title, ax, sc in papers]
    out = PAPDECL + (".tmp" if not a.limit else ".test")
    if os.path.exists(out): os.remove(out)
    db = sqlite3.connect(out)
    db.executescript("create table pdecl(id integer primary key, pid, repo, year, dir, fullname, kind, module, path, line int, stmt, doc, sorry int, megas, nmega int, rank int, hl int);"
                     "create table pmeta(k primary key, v);"
                     "create virtual table pp using fts5(fullname, nametok, doc, stmt, title, pid UNINDEXED, tokenize='unicode61');")
    t = time.time(); n = nh = npap = 0; missing = 0
    with ProcessPoolExecutor(a.workers, initializer=_init) as ex:
        for k, ((pid, repo, year, dr, title), rows) in enumerate(ex.map(scan_paper, tasks, chunksize=16)):
            if not rows: missing += 1; continue
            npap += 1
            for r in rows:
                cur = db.execute("insert into pdecl(pid, repo, year, dir, fullname, kind, module, path, line, stmt, doc, sorry, megas, nmega, rank, hl) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                 (pid, repo, year, dr, r["fullname"], r["kind"], r["module"], dr + "/" + r["path"], r["line"], r["stmt"], r["doc"], r["sorry"], r["megas"],
                                  len([m for m in r["megas"].split(",") if m]), r["rank"], r["hl"]))
                db.execute("insert into pp(rowid, fullname, nametok, doc, stmt, title, pid) values(?,?,?,?,?,?,?)",
                           (cur.lastrowid, r["fullname"], ntok(r["fullname"]), r["doc"], r["stmt"], megadeps.norm_title(title or ""), pid))
                n += 1; nh += r["hl"]
            if k % 500 == 0: print(f"  {k}/{len(tasks)} papers, {n} theorems, {time.time() - t:.0f} s", flush=True); db.commit()
    db.execute("create index pd_pid on pdecl(pid)"); db.execute("create index pd_name on pdecl(fullname)")
    for y in years: db.execute("insert or replace into pmeta values(?,?)", (f"sha-{y}", sha.get(f"sha-{y}", "")))
    db.execute("insert or replace into pmeta values('built', ?)", (time.strftime("%Y-%m-%d %H:%M"),))
    db.commit(); db.close()
    if not a.limit: os.replace(out, PAPDECL)
    print(f"done: {npap} papers with sources ({missing} without a Papers/ directory checked out), {n} theorems, {nh} headline theorems selected for embedding, {time.time() - t:.0f} s -> {PAPDECL if not a.limit else out}")

if __name__ == "__main__": main()
