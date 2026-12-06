"""Cross-repo lemma import: copy a lemma's source (and, recursively, the same-repo lemmas it uses that are not in
Mathlib) from a shallow clone of the repo at the SHA indexed in decls.sqlite. Each piece is wrapped in a section
with the file's preceding top-level `open` lines. Returns Lean text to paste before the goal."""
import sqlite3, re, os, subprocess, threading
from config import A, DECLS, TARGET_NAMES, REPOS_META
_names = None; _lock = threading.Lock()
def mathlib_names():
    global _names
    with _lock:
        if _names is None:
            _names = set(l.split("\t", 1)[0] for l in open(TARGET_NAMES))
    return _names
CMD = re.compile(r"^(theorem|lemma|def|abbrev|instance|structure|class|inductive|noncomputable|private|protected|@\[|/--|--|end\b|namespace|section|open|variable|universe|set_option|#|attribute|example|omit|include|irreducible_def|scoped|local|macro|syntax|notation|elab|alias|deriving|mutual)")
_ns = None
def namespaces():
    global _ns
    if _ns is None:
        ns = set()
        for n in mathlib_names():
            p = n.split(".")
            for k in range(1, len(p)): ns.add(".".join(p[:k]))
        _ns = ns
    return _ns
def fix_open(line):
    toks = line.split(); NS = namespaces()
    if "(" in line or "hiding" in line or "renaming" in line:
        return line if len(toks) > 1 and toks[1] in NS else ""
    head = ["open"] + (["scoped"] if len(toks) > 1 and toks[1] == "scoped" else [])
    keep = [t for t in toks[len(head):] if t in NS]
    return " ".join(head + keep) if keep else ""
_clone_lock = threading.Lock()
def ensure_clone(repo):
    d = A + f"repos/{repo}/"
    with _clone_lock:
        ok = os.path.isdir(d + ".git") and subprocess.run(["git", "-C", d, "rev-parse", "--verify", "HEAD"], capture_output=True).returncode == 0
        if not ok:
            import shutil; shutil.rmtree(d, ignore_errors=True)
            subprocess.run([A + "clone.sh", repo], check=True, timeout=900)
    return d
def extract(root, path, line):
    L = open(root + path, encoding="utf-8").read().split("\n")
    i = line - 1; j = i + 1
    while j < len(L) and not CMD.match(L[j]): j += 1
    while j > i + 1 and not L[j - 1].strip(): j -= 1
    opens = [l for l in L[:i] if re.match(r"^open\s", l) and not re.search(r"\sin\s*$", l)]
    return "\n".join(L[i:j]), opens
def import_decl(repo, fullname, forbid_short, max_decls=25, max_lines=500):
    db = sqlite3.connect(DECLS)
    rows = db.execute("select fullname, path, line, name from decl where repo=?", (repo,)).fetchall()
    by_full = {r[0]: r for r in rows}; by_last = {}
    for r in rows: by_last.setdefault(r[0].split(".")[-1], []).append(r)
    if fullname not in by_full:
        c = [r for r in by_last.get(fullname.split(".")[-1], []) if r[0].endswith(fullname)]
        if not c: return None, f"no lemma named {fullname} in {repo}"
        fullname = c[0][0]
    root = ensure_clone(repo); ML = mathlib_names()
    order, seen, texts, edges = [], set(), {}, {}
    def visit(fn, depth):
        if fn in seen or len(seen) >= max_decls: return
        seen.add(fn); r = by_full[fn]; edges[fn] = set()
        if r[0].split(".")[-1] == forbid_short:   # the goal itself (or a same-named copy): never import, mark as poison
            texts[fn] = ("", []); order.append(fn); return
        try: txt, opens = extract(root, r[1], r[2])
        except Exception as e: texts[fn] = (f"-- could not extract {fn}: {e}", []); order.append(fn); return
        texts[fn] = (txt, opens)
        code = re.sub(r"/-.*?-/", " ", txt, flags=re.S); code = re.sub(r"--[^\n]*", " ", code)
        parts = fn.split(".")[:-1]; nss = [".".join(parts[:k]) for k in range(len(parts), 0, -1)]
        for o in opens: nss += o.split()[1:]
        for tok in set(re.findall(r"[A-Za-z_][\w.'₀-₉!?]*", code)):
            for cf in [tok] + [p + "." + tok for p in nss if p and p not in ("scoped",)]:
                if cf in by_full and cf != fn and cf not in ML:
                    edges[fn].add(cf); visit(cf, depth + 1)
        order.append(fn)
    visit(fullname, 0)
    # poison = goal-named lemmas and everything that (transitively) uses one
    poison = {f for f in order if by_full[f][0].split(".")[-1] == forbid_short}
    changed = True
    while changed:
        changed = False
        for f, es in edges.items():
            if f not in poison and es & poison: poison.add(f); changed = True
    note = ""
    if poison:
        note = f" (excluded {len(poison)} lemma(s) that use the goal itself: " + ", ".join(sorted(poison)[:6]) + ")"
        if fullname in poison:
            note = f"; {fullname} itself uses the goal and was NOT imported; imported only its other helpers" + note
    order = [f for f in order if f not in poison]
    if not order: return None, f"refusing: {fullname} depends on the goal and has no other importable helpers"
    out = []
    for fn in order:
        txt, opens = texts[fn]; r = by_full[fn]
        short = r[3]
        txt = re.sub(r"^(private\s+|protected\s+)", "", txt)
        txt = re.sub(r"^((?:@\[[^\]]*\]\s*)?(?:theorem|lemma))\s+" + re.escape(short) + r"(?=[\s({\[⦃:])", lambda m: m.group(1) + " " + fn, txt, count=1)
        out.append(f"-- imported from {repo}: {r[1]}:{r[2]}\nsection\n" + "\n".join(x for x in sorted(set(fix_open(o) for o in opens)) if x) + "\n" + txt + "\nend\n")
    text = "\n".join(out)
    if text.count("\n") > max_lines: return None, f"import too large ({text.count(chr(10))} lines, cap {max_lines})"
    return text, f"imported {len(order)} lemma(s) from {repo}: " + ", ".join(order) + note
def resolve_import(spec, forbid_short):
    """lenient: accept 'REPO NAME', 'NAME', or 'REPO.path.NAME'; return (repo, fullname) or (None, msg)"""
    repos = set(l.split("\t")[0] for l in open(REPOS_META)) - {"batteries", "aesop", "atlas-lean", "NavierStokesAndEuler"}
    low = {r.lower(): r for r in repos}
    p = spec.replace(",", " ").split()
    repo = None
    if p and p[0].lower().rstrip(".") in low: repo = low[p[0].lower().rstrip(".")]; p = p[1:]
    elif p and p[0].split(".")[0].lower() in low: repo = low[p[0].split(".")[0].lower()]
    if not p: return None, "no lemma name given: use <import>REPO FULL.NAME</import>"
    name = p[-1]
    db = sqlite3.connect(DECLS)
    q = "select repo, fullname from decl where fullname=? or fullname like ?"
    rows = [r for r in db.execute(q, (name, "%." + name.split(".")[-1])).fetchall() if r[0] in repos and (r[1] == name or r[1].endswith("." + name) or name.endswith("." + r[1]) or r[1].split(".")[-1] == name.split(".")[-1])]
    if repo: rows = [r for r in rows if r[0] == repo]
    rows.sort(key=lambda r: (r[1] != name, not r[1].endswith(name), len(r[1])))
    if not rows: return None, f"no lemma matching '{spec}' in the indexed projects; use the exact name shown in search results"
    return rows[0]
if __name__ == "__main__":
    import sys; t, msg = import_decl(sys.argv[1], sys.argv[2], "zzz"); print(msg); print(t)
