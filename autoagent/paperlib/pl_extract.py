"""Extract PaperLib declarations from source ($PAPERLIB_HOME/fp) into $PAPERLIB_HOME/data/paperlib.sqlite.
Tables: decl(id, fullname, name, kind, module, path, line, attrs, mega, mega_cor, private, doc, stmt),
        imp(module, dep), FTS5 p(fullname, nametok, stmt, repo, path, line) (same layout as copilot premises.sqlite)."""
import os, re, sqlite3, sys, time
from concurrent.futures import ProcessPoolExecutor
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PAPERLIB_HOME, PLDB
ROOT = os.path.join(PAPERLIB_HOME, "fp") + os.sep; OUT = PLDB
KW = r"(theorem|lemma|def|abbrev|structure|class inductive|class|inductive|instance|irreducible_def|opaque|megatheorem|axiom)"
DECL = re.compile(r"^((?:@\[[^\]]*\]\s*)*)((?:(?:private|protected|noncomputable|partial|unsafe|nonrec|public|scoped|local)\s+)*)" + KW + r"(?:\s+([^\s:({\[⦃]+))?")
ATTR_LINE = re.compile(r"^@\[([^\]]*)\]\s*$")
def ntok(n): return " ".join(re.split(r"[._]+|(?<=[a-z])(?=[A-Z])", n))
def parse(path):
    mod = path[:-5].replace("/", ".")
    try: L = open(ROOT + path, encoding="utf-8").read().split("\n")
    except Exception: return mod, [], []
    imps = [m.group(1) for l in L[:200] for m in [re.match(r"^(?:public\s+|meta\s+)*import\s+(?:all\s+)?(\S+)", l)] if m]
    ns = []  # stack of (kind, name)
    out = []; pend_attr = []; doc = None; i = 0; n = len(L)
    while i < n:
        l = L[i]
        if l.startswith("/--"):
            j = i; buf = [l]
            while "-/" not in L[j] and j + 1 < n: j += 1; buf.append(L[j])
            doc = " ".join(" ".join(buf).replace("/--", "").replace("-/", "").split())[:600]; i = j + 1; continue
        if l.startswith("/-"):
            j = i
            while "-/" not in L[j] and j + 1 < n: j += 1
            i = j + 1; continue
        m = re.match(r"^namespace\s+(\S+)", l)
        if m: ns.append(("ns", m.group(1))); i += 1; doc = None; continue
        m = re.match(r"^(?:noncomputable\s+|public\s+)*section(?:\s+(\S+))?", l)
        if m: ns.append(("sec", m.group(1))); i += 1; continue
        m = re.match(r"^end(?:\s+(\S+))?\s*$", l)
        if m:
            if ns: ns.pop()
            i += 1; continue
        am = ATTR_LINE.match(l)
        if am: pend_attr.append(am.group(1)); i += 1; continue
        m = DECL.match(l)
        if m and (m.group(4) or m.group(3) in ("instance",)):
            attrs = pend_attr + re.findall(r"@\[([^\]]*)\]", m.group(1)); pend_attr = []
            kind = m.group(3); name = m.group(4) or ""
            mods = m.group(2) or ""
            # statement: up to top-level ':=' or ' where' (cap 40 lines)
            buf = []; j = i
            while j < n and j < i + 40:
                s = L[j]; buf.append(s)
                if ":=" in s or re.search(r"\swhere\s*$", s) or (j > i and (s.startswith("  |") or not s.strip())): break
                j += 1
            st = "\n".join(buf); st = st.split(":=")[0]; st = re.sub(r"\swhere\s*$", "", st)
            st = re.sub(r"^(@\[[^\]]*\]\s*)*", "", st)
            if name.startswith("_root_."): full = name[7:]
            else:
                pre = ".".join(x[1] for x in ns if x[0] == "ns")
                full = (pre + "." + name) if pre and name else name
            a = ",".join(attrs)
            out.append((full, name.split(".")[-1], kind, mod, path, i + 1, a, int(kind == "megatheorem" or re.search(r"\bmegatheorem\b", a) is not None),
                        int("megatheorem_corollary" in a), int("private" in mods), doc, st[:1200]))
            doc = None; i = j + 1; continue
        if l.strip() and not l.startswith(" "): pend_attr = [] if not l.startswith("@[") else pend_attr; doc = None if not l.startswith("@[") else doc
        i += 1
    return mod, out, imps
def main():
    files = []
    for d, _, fs in os.walk(ROOT + "PaperLib"):
        for f in fs:
            if f.endswith(".lean"): files.append(os.path.relpath(os.path.join(d, f), ROOT))
    files.append("PaperLib.lean"); files.sort()
    print(len(files), "files", flush=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    if os.path.exists(OUT): os.remove(OUT)
    c = sqlite3.connect(OUT)
    c.execute("create table decl(id integer primary key, fullname, name, kind, module, path, line int, attrs, mega int, mega_cor int, private int, doc, stmt)")
    c.execute("create table imp(module, dep)")
    c.execute("create virtual table p using fts5(fullname, nametok, stmt, repo UNINDEXED, path UNINDEXED, line UNINDEXED, tokenize='unicode61')")
    t = time.time(); k = 0
    with ProcessPoolExecutor(6) as ex:
        for mod, decls, imps in ex.map(parse, files, chunksize=200):
            c.executemany("insert into decl(fullname,name,kind,module,path,line,attrs,mega,mega_cor,private,doc,stmt) values (?,?,?,?,?,?,?,?,?,?,?,?)", decls)
            c.executemany("insert into imp values (?,?)", [(mod, x) for x in imps])
            k += 1
            if k % 5000 == 0: print(k, round(time.time() - t), flush=True); c.commit()
    c.execute("insert into p(rowid, fullname, nametok, stmt, repo, path, line) select id, fullname, fullname || ' ' || name, coalesce(doc,'') || ' ' || stmt, 'PaperLib', path, line from decl where private=0")
    # nametok with camel/underscore split
    rows = c.execute("select id, fullname from decl where private=0").fetchall()
    c.executemany("update p set nametok=? where rowid=?", [(ntok(f), i) for i, f in rows])
    c.execute("create index di on decl(fullname)"); c.execute("create index dm on decl(module)"); c.execute("create index im on imp(module)")
    c.commit(); print("done", c.execute("select count(*), sum(mega), sum(mega_cor), sum(private) from decl").fetchone(), round(time.time() - t), flush=True)
if __name__ == "__main__": main()
