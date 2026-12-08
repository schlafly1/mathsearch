#!/usr/bin/env python3
"""arXiv paper search: where is this paper formalized, what are its main theorems, and which unproved PaperLib megatheorems do they rest on?
  python3 paper.py 2407.14091            # by arXiv id
  python3 paper.py "d-degree Erdős-Ko-Rado theorem"   # by title words (local catalog; arXiv API fallback)
  python3 verdict.py --paper 2407.14091 [--json] [--max-theorems 8] [--online]
Sources: the formal-papers-2024/2025/2026 repos (paper catalog built by build_paperidx.py from formalization.yaml; the paper's Lean files are fetched
on demand with a sparse git fetch of just that directory, a few MB) and PaperLib module docstrings that cite the arXiv id.
Dependencies are a textual approximation (it can miss indirect uses, but found no false positives in a check against `#print axioms`): identifiers in each theorem's source (and in the paper's own helper lemmas it uses, transitively) that name
a PaperLib megatheorem or megatheorem corollary visible through the paper's imports, expanded through corollary -> megatheorem edges (dep table).
The paper-level 'declared axioms' line comes from the paper's formalization.yaml (`status.axioms`) and is the authoritative paper-wide summary."""
import argparse, json, os, re, sqlite3, subprocess, sys, time, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from config import PAPERS_HOME, PAPERIDX, PLDB, FP_SHA
import megadeps
from lookup import clip, emit
from search import body, link as pl_link

STD = {"propext", "Classical.choice", "Quot.sound"}
ID_RE = re.compile(r"(?:arxiv\s*[:/]\s*)?\b(\d{4}\.\d{4,5})(?:v\d+)?\b|\b([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?\b", re.I)
STOP = set("the a an of and or for to in on with by is are be that this any every all some each its it as at from on theorem theorems".split())

def parse_query(q):
    m = ID_RE.search(q.strip())
    if m and len(q.strip()) <= len(m.group(0)) + 8: return (m.group(1) or m.group(2)), None
    return None, q

def git(repo, *a, check=False):
    r = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)
    if check and r.returncode: raise RuntimeError(r.stderr.strip()[-300:])
    return r

def ro(path):
    if not os.path.isfile(path): return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)

def fts_title(db, text, k=5):
    toks = [t for t in re.findall(r"[^\W_]{2,}", megadeps.norm_title(text)) if t.lower() not in STOP][:15]
    if not toks: return [], 0
    q = " OR ".join('"' + t.replace('"', "") + '"' for t in toks)
    rows = db.execute("select p.id, p.pid, p.repo, p.year, p.dir, p.title, p.authors, p.cats, p.submitted, p.axioms, p.sorry_count, p.nlean, p.source, bm25(paper_fts, 5.0, 1.0, 5.0) "
                      "from paper_fts join paper p on p.id = paper_fts.rowid where paper_fts match ? order by bm25(paper_fts, 5.0, 1.0, 5.0) limit ?", (q, k)).fetchall()
    return rows, len(toks)

COLS = "id pid repo year dir title authors cats submitted axioms sorry_count nlean source".split()
def row_dict(r): return dict(zip(COLS, r[:12]))

def coverage(title, text):
    """(fraction of the query's content words found in the title, fraction of the title's content words found in the query)"""
    clean = lambda x: [t.lower() for t in re.findall(r"[^\W_]{2,}", megadeps.norm_title(x)) if t.lower() not in STOP]
    tt, qq = set(clean(title)), clean(text)
    q = (sum(1 for t in qq if t in tt) / len(qq)) if qq else 0
    t = (sum(1 for x in tt if x in set(qq)) / len(tt)) if tt else 0
    return q, t

def arxiv_api(title_words=None, arxiv_id=None, timeout=15):
    """map a title to (id, title) candidates, or an id to its title, via the public arXiv API"""
    if arxiv_id: params = {"id_list": arxiv_id}
    else:
        words = " ".join(re.findall(r"[^\W_]{2,}", megadeps.norm_title(title_words))[:12])
        params = {"search_query": 'ti:"' + words + '"', "max_results": "3"}
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
    try: xml = urllib.request.urlopen(url, timeout=timeout).read().decode("utf-8", "replace")
    except Exception as e: return [], str(e)
    out = []
    for ent in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        i = re.search(r"<id>\s*https?://arxiv.org/abs/([^<\s]+?)(?:v\d+)?\s*</id>", ent); t = re.search(r"<title>(.*?)</title>", ent, re.S)
        if i and t: out.append((i.group(1), " ".join(t.group(1).split())))
    return out, None

def ensure_source(p):
    """make sure the paper's directory is checked out in its (sparse, blob-less) clone; returns (dir, error)"""
    clone = os.path.join(PAPERS_HOME, p["repo"].replace("formal-papers-", "fp-"))
    if not os.path.isdir(os.path.join(clone, ".git")): return None, f"paper repo clone not found at {clone}; run: python3 build_paperidx.py"
    d = os.path.join(clone, p["dir"])
    if not any(f.endswith(".lean") for _, _, fs in os.walk(d) for f in fs):
        git(clone, "sparse-checkout", "add", "/" + p["dir"] + "/")
        r = git(clone, "checkout", "-q", "HEAD")
        if r.returncode: return None, "git checkout failed: " + r.stderr.strip()[-200:]
    return d, None

def clone_sha(p, meta):
    clone = os.path.join(PAPERS_HOME, p["repo"].replace("formal-papers-", "fp-"))
    r = git(clone, "rev-parse", "HEAD")
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else meta.get("sha-" + p["year"], "HEAD")

def paperlib_mentions(pl, pid):
    return [{"module": m, "path": pth, "title": (re.match(r"#\s*(.+?)(?:\s+This\b|\s+##|$)", doc or "") or [None, ""])[1][:100], "url": f"https://github.com/google-deepmind/formal-papers/blob/{FP_SHA}/{pth}"}
            for m, pth, doc in pl.execute("select module, path, doc from moddoc where doc like ? limit 8", ("%" + pid + "%",))]

def mega_info(pl, name):
    r = pl.execute("select module, path, line, doc, mega, mega_cor from decl where fullname=? and private=0 order by mega desc limit 1", (name,)).fetchone()
    if not r: return {"name": name, "module": None, "url": None, "headline": ""}
    doc = " ".join((r[3] or "").split()); hl = re.match(r"\*\*(.+?)\*\*", doc)
    return {"name": name, "module": r[0], "file": f"{r[1]}:{r[2]}", "url": pl_link("PaperLib", r[1], r[2]), "headline": (hl.group(1) if hl else doc[:120]),
            "kind": "megatheorem" if r[4] else ("megatheorem corollary" if r[5] else "theorem")}

def analyze(p, pl, idx, max_theorems=8):
    t0 = time.time(); out = {"paper": p["pid"], "title": p["title"], "authors": p["authors"], "arxiv_categories": p["cats"], "submitted": p["submitted"],
                             "repo": p["repo"], "dir": p["dir"], "formalized": True}
    meta = dict(idx.execute("select k, v from meta"))
    sha = None
    d, err = ensure_source(p)
    sha = clone_sha(p, meta)
    out["repo_url"] = f"https://github.com/google-deepmind/{p['repo']}/tree/{sha}/{p['dir']}"
    decl_axioms = [a for a in (p["axioms"] or "").split(",") if a]
    nonstd = [a for a in decl_axioms if a not in STD]
    out["declared_axioms"] = {"source": "formalization.yaml status.axioms", "standard_only": not nonstd, "sorry_count": p["sorry_count"],
                              "megatheorems": [mega_info(pl, a.replace(".megatheoremAx", "")) for a in nonstd]}
    if err:
        out["error"] = err; out["main_theorems"] = []; out["timing_s"] = round(time.time() - t0, 2); return out
    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(os.path.join(d, "Papers")) for f in fs if f.endswith(".lean")) if os.path.isdir(os.path.join(d, "Papers")) else []
    readme = ""
    try: readme = open(os.path.join(d, "README.md"), encoding="utf-8", errors="replace").read()
    except OSError: pass
    disc = len(re.findall(r"^\s*\d+\.\s+\*\*", readme, re.M)) if re.search(r"discrepanc|counterexample|erroneous", readme, re.I) else 0
    if disc: out["readme_notes"] = f"README.md records {disc} discrepanc{'y' if disc == 1 else 'ies'}/counterexample note(s) about the source paper (see {out['repo_url']}/README.md)"
    decls = []; mods = []; imps = set()
    for f in files:
        rel = os.path.relpath(f, d).replace(os.sep, "/"); mod = megadeps.module_of(rel); mods.append(mod)
        text = open(f, encoding="utf-8", errors="replace").read()
        imps.update(megadeps.imports(text))
        for x in megadeps.parse_decls(text):
            x["module"] = mod; x["path"] = rel; decls.append(x)
    R = megadeps.Resolver(pl, idx)
    vis = R.closure(imps)
    out["n_files"] = len(files); out["n_decls"] = len(decls)
    out["paperlib_imports"] = {"direct": sorted(i for i in imps if i.startswith("PaperLib"))[:30],
                               "closure_modules": len(vis),
                               "megatheorems_in_closure": sum(1 for fn, v in R.decl.items() if v[1] and v[0] in vis)}
    # local graph (paper's own declarations)
    suffix = {}
    for i, x in enumerate(decls):
        parts = x["fullname"].split(".")
        for k in range(len(parts)): suffix.setdefault(".".join(parts[k:]), []).append(i)
    # edges src -> dst between PaperLib megatheorems/corollaries
    dep = {}
    for s, t in idx.execute("select src, dst from dep"): dep.setdefault(s, []).append(t)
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
        pls = R.refs(text, vis, x["ns"])
        cache[i] = (loc, pls); return cache[i]
    def deps_of(i):
        seen = set(); st = [i]; direct = set()
        while st:
            a = st.pop()
            if a in seen: continue
            seen.add(a); loc, pls = refs(a); direct |= pls; st.extend(loc)
        megas = set(); cors = set(); seen2 = set(); st = list(direct)
        while st:
            n = st.pop()
            if n in seen2: continue
            seen2.add(n); v = R.decl.get(n)
            if v and v[1]: megas.add(n)
            elif v: cors.add(n)
            st.extend(dep.get(n, ()))
        return sorted(direct), sorted(megas), len(seen) - 1
    thm = [i for i, x in enumerate(decls) if x["kind"] in ("theorem", "lemma") and not x["private"]]
    rd = readme
    def score(i):
        x = decls[i]; base = os.path.basename(x["path"])[:-5]; short = x["name"].split(".")[-1]
        s = 0
        if re.match(r"(?i)main", base): s += 4
        if x["doc"] and re.search(r"(?i)\bmain (theorem|result)", x["doc"]): s += 3
        if x["doc"]: s += 1
        if short and re.search(r"`[^`\n]*\b" + re.escape(short) + r"\b[^`\n]*`", rd): s += 2
        if re.search(r"witness|example|_def$|nonvacu", x["fullname"], re.I): s -= 3
        return (-s, x["path"], x["line"])
    ranked = sorted(thm, key=score)
    sel = ranked[:max_theorems]
    out["n_theorems"] = len(thm)
    users = {}   # megatheorem -> public theorems of this paper that (textually) depend on it
    for i in thm:
        for m in deps_of(i)[1]: users.setdefault(m, []).append(decls[i]["fullname"])
    for m in out["declared_axioms"]["megatheorems"]:
        u = users.get(m["name"], []); m["used_by"] = u[:5]; m["n_used_by"] = len(u)
    out["main_theorems"] = []
    for i in sel:
        x = decls[i]; direct, megas, nloc = deps_of(i)
        out["main_theorems"].append({
            "name": x["fullname"], "module": x["module"], "kind": x["kind"], "file": f"{x['path']}:{x['line']}",
            "url": f"https://github.com/google-deepmind/{p['repo']}/blob/{sha}/{p['dir']}/{x['path']}#L{x['line']}",
            "statement": clip(body(x["stmt"]), 420), "docstring": clip(x["doc"] or "", 240),
            "uses_paperlib": [{"name": n, "kind": ("megatheorem" if R.decl[n][1] else "megatheorem corollary")} for n in direct],
            "depends_on_megatheorems": [mega_info(pl, m) for m in megas], "local_lemmas_used": nloc,
            "has_sorry": bool(re.search(r"\bsorry\b", x["body"]))})
    out["timing_s"] = round(time.time() - t0, 2)
    return out

def find(query, pl, idx, online=False):
    """-> (paper row dict or None, candidates, notes)"""
    pid, title = parse_query(query); notes = []; cands = []
    if pid:
        rows = idx.execute("select " + ",".join(COLS) + " from paper where pid=? or dir=? order by year", (pid, "arxiv/" + pid)).fetchall()
        cands = [dict(zip(COLS, r)) for r in rows]
        return (cands[0] if cands else None), cands, pid, notes
    rows, nt = fts_title(idx, title)
    cands = [row_dict(r) for r in rows]
    qc, tc = coverage(cands[0]["title"], title) if cands else (0, 0)
    if cands and qc >= 0.85 and (tc >= 0.4 or (qc == 1 and nt >= 4)) and not online: return cands[0], cands[1:], None, notes
    ar, err = arxiv_api(title_words=title)
    if err: notes.append("arXiv API unavailable: " + err)
    for aid, atitle in ar:
        rows = idx.execute("select " + ",".join(COLS) + " from paper where pid=?", (aid,)).fetchall()
        if rows:
            notes.append(f"title matched arXiv:{aid} \"{atitle}\" via the arXiv API")
            return dict(zip(COLS, rows[0])), cands, aid, notes
    if ar: notes.append("closest arXiv titles: " + "; ".join(f"{a} \"{t}\"" for a, t in ar))
    if cands and qc >= 0.8 and tc >= 0.3: return cands[0], cands[1:], None, notes + ["low-confidence title match (arXiv could not confirm it)"]
    return None, cands, (ar[0][0] if ar else None), notes

def paper_search(query, max_theorems=8, online=False):
    t0 = time.time(); pl = ro(PLDB); idx = ro(PAPERIDX)
    if pl is None: raise FileNotFoundError(f"PaperLib index not found at {PLDB}. Get the indexes: ./build_indexes.sh --download-indexes (or ./build_indexes.sh to rebuild)")
    if idx is None: raise FileNotFoundError(f"paper index not found at {PAPERIDX}. Build it with: python3 build_paperidx.py (cheap, ~1 min)")
    p, cands, pid, notes = find(query, pl, idx, online)
    if p is None:
        mentions = paperlib_mentions(pl, pid) if pid else []
        if pid and not any("arXiv" in n for n in notes):
            ar, err = arxiv_api(arxiv_id=pid, timeout=8)
            if ar: notes.append(f"arXiv:{ar[0][0]} is \"{ar[0][1]}\"")
        r = {"query": query, "formalized": False, "arxiv_id": pid, "notes": notes, "paperlib_modules_citing": mentions,
             "similar_catalog_entries": [{"paper": c["pid"], "title": c["title"], "repo": c["repo"]} for c in cands[:3]],
             "message": "No formalization found in formal-papers-2024/2025/2026" + (" or in PaperLib module docstrings" if not mentions else " (PaperLib modules cite it, see below)")}
    else:
        r = analyze(p, pl, idx, max_theorems); r["query"] = query; r["notes"] = notes
        r["paperlib_modules_citing"] = paperlib_mentions(pl, p["pid"])
        r["other_candidates"] = [{"paper": c["pid"], "title": c["title"], "repo": c["repo"]} for c in cands[:3] if c["pid"] != p["pid"]]
    r["total_s"] = round(time.time() - t0, 2)
    return r

def to_text(r):
    o = []
    if not r.get("formalized"):
        o.append(f"Paper: {r['query']}"); o.append(r["message"] + ".")
        if r.get("arxiv_id"): o.append(f"arXiv id: {r['arxiv_id']}")
        for n in r.get("notes", []): o.append("note: " + n)
        for m in r.get("paperlib_modules_citing", []): o.append(f"  PaperLib module citing it: {m['module']}  {m['url']}")
        for c in r.get("similar_catalog_entries", []): o.append(f"  similar title in catalog: {c['paper']} {c['title']} [{c['repo']}]")
        o.append(f"({r['total_s']} s)"); return "\n".join(o)
    o.append(f"arXiv:{r['paper']}  {r['title']}")
    o.append(f"authors: {r['authors']}   categories: {r['arxiv_categories']}   submitted: {r['submitted']}")
    o.append(f"formalization: {r['repo_url']}")
    da = r["declared_axioms"]
    if da["standard_only"]: o.append(f"declared axioms (formalization.yaml): standard only (propext, Classical.choice, Quot.sound); sorry count {da['sorry_count']}")
    else:
        o.append(f"declared axioms (formalization.yaml): DEPENDS ON {len(da['megatheorems'])} unproved PaperLib megatheorem(s); sorry count {da['sorry_count']}")
        for m in da["megatheorems"]:
            o.append(f"    - {m['name']}" + (f" ({m['headline']})" if m.get("headline") else "") + (f"  {m['url']}" if m.get("url") else ""))
            if m.get("n_used_by"): o.append(f"      used by {m['n_used_by']} theorem(s) here, e.g. " + ", ".join(x.split('.')[-1] for x in m["used_by"][:3]))
    for k in ("readme_notes", "error"):
        if r.get(k): o.append(f"{k.replace('_', ' ')}: {r[k]}")
    for n in r.get("notes", []): o.append("note: " + n)
    if "n_files" in r:
        pi = r["paperlib_imports"]
        o.append(f"{r['n_files']} Lean files, {r['n_decls']} declarations, {r['n_theorems']} public theorems; imports {len(pi['direct'])} PaperLib modules "
                 f"(closure {pi['closure_modules']} modules containing {pi['megatheorems_in_closure']} megatheorems: an upper bound on what it could use)")
    mt = r["main_theorems"]
    if mt: o.append(""); o.append(f"main theorems (top {len(mt)} of {r.get('n_theorems', '?')}):")
    for k, t in enumerate(mt, 1):
        o.append(f"{k:>2}. {t['name']}   [{t['kind']}]" + ("  SORRY" if t["has_sorry"] else ""))
        o.append(f"    {t['statement']}")
        if t["docstring"]: o.append(f"    doc: {t['docstring']}")
        o.append(f"    link: {t['url']}")
        dm = t["depends_on_megatheorems"]
        if dm:
            o.append(f"    depends on {len(dm)} megatheorem(s) (unproved, axiom-backed):")
            for m in dm[:6]: o.append(f"      - {m['name']}" + (f" ({m['headline'][:80]})" if m.get("headline") else "") + (f"  {m['url']}" if m.get("url") else ""))
            if len(dm) > 6: o.append(f"      … and {len(dm) - 6} more")
        else:
            u = t["uses_paperlib"]
            o.append("    no megatheorem found in its text dependencies" + (f" (uses {len(u)} PaperLib decls)" if u else " (uses no PaperLib declarations by name)"))
    if r.get("paperlib_modules_citing"):
        o.append(""); o.append("PaperLib modules whose docstrings cite this arXiv id:")
        for m in r["paperlib_modules_citing"][:5]: o.append(f"  - {m['module']}  {m['url']}")
    if r.get("other_candidates"):
        o.append(""); o.append("other title matches: " + "; ".join(f"{c['paper']} {c['title'][:60]}" for c in r["other_candidates"]))
    o.append(f"\n({r['total_s']} s)")
    return "\n".join(o)

def add_args(ap):
    ap.add_argument("--max-theorems", type=int, default=8, help="how many main theorems to list for --paper (default 8)")
    ap.add_argument("--online", action="store_true", help="--paper: always consult the arXiv API to map a title to an id")

def run_cli(a, query):
    emit(a, (r := paper_search(query, a.max_theorems, a.online)), to_text(r))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("query", help="arXiv id or title words"); add_args(ap)
    ap.add_argument("--json", nargs="?", const="-", help="print JSON on stdout (bare), or write it to FILE")
    a = ap.parse_args(); run_cli(a, a.query)
