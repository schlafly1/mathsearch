"""Lean source scanning shared by build_paperidx.py and paper.py: a light declaration parser (no elaboration) and a name resolver that maps
identifiers in Lean text to PaperLib megatheorems / megatheorem corollaries (restricted to the modules the text can actually see via imports).
This is a textual approximation of the real dependency graph (it cannot see through `open` namespaces, instances or tactics that pull in
a megatheorem implicitly); `#print axioms` is the authoritative check."""
import re, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
from leanparse import strip_comments

KW = r"(theorem|lemma|def|abbrev|structure|class inductive|class|inductive|instance|irreducible_def|opaque|megatheorem|axiom)"
DECL = re.compile(r"^((?:@\[(?:[^\[\]]|\[[^\]]*\])*\]\s*)*)((?:(?:private|protected|noncomputable|partial|unsafe|nonrec|public|scoped|local)\s+)*)" + KW + r"(?:\s+([^\s:({\[⦃]+))?")
CMD = re.compile(r"^(?:@\[|/--|/-!|/-|theorem\b|lemma\b|def\b|abbrev\b|instance\b|class\b|structure\b|inductive\b|example\b|end\b|namespace\b|section\b|open\b|"
                 r"variable\b|universe\b|#|attribute\b|set_option\b|local\b|scoped\b|private\b|protected\b|noncomputable\b|macro|syntax\b|elab\b|notation\b|"
                 r"infix|prefix\b|postfix\b|alias\b|export\b|import\b|mutual\b|omit\b|include\b|opaque\b|axiom\b|megatheorem\b|irreducible_def\b|unsafe\b|partial\b|"
                 r"nonrec\b|public\b|meta\b)")
TOKEN = re.compile(r"[A-Za-z_\u0370-\u03ff\u1f00-\u1fff][\w.'!?\u0370-\u03ff\u1f00-\u1fff\u2080-\u2089]*")
IMPORT = re.compile(r"^(?:(?:public|meta)\s+)*import\s+(?:all\s+)?(\S+)", re.M)

def module_of(path):
    return path[:-5].replace("/", ".") if path.endswith(".lean") else path

def imports(text):
    head = text[: text.find("\n/-!")] if "\n/-!" in text else text[:6000]
    return IMPORT.findall(head)

def depth0_find(s, sub):
    d = 0; i = 0; n = len(s); L = len(sub)
    while i < n:
        c = s[i]
        if c in "([{⦃⟨": d += 1
        elif c in ")]}⦄⟩": d -= 1
        elif d <= 0 and s.startswith(sub, i): return i
        i += 1
    return -1

def parse_decls(text):
    """-> list of dicts {fullname, name, kind, line, attrs, doc, stmt, body, private}. `body` is the comment-free text of the whole declaration (statement + proof)."""
    raw = text.split("\n"); clean = strip_comments(text).split("\n")
    n = len(raw)
    starts = [i for i, l in enumerate(raw) if CMD.match(l)]
    ns = []; out = []; doc = None; pend_attr = []; i = 0
    cmd_starts = set(starts)
    # precompute the next command start after each line
    nxt = [n] * (n + 1)
    last = n
    for k in range(n - 1, -1, -1):
        nxt[k] = last
        if k in cmd_starts: last = k
    k = 0
    while k < n:
        l = raw[k]
        if l.startswith("/--"):
            j = k; buf = [l]
            while "-/" not in raw[j] and j + 1 < n: j += 1; buf.append(raw[j])
            doc = " ".join(" ".join(buf).replace("/--", "").replace("-/", "").split())[:800]; k = j + 1; continue
        if l.startswith("/-"):
            j = k
            while "-/" not in raw[j] and j + 1 < n: j += 1
            k = j + 1; doc = None; continue
        m = re.match(r"^namespace\s+(\S+)", l)
        if m: ns.append(("ns", m.group(1))); k += 1; doc = None; continue
        if re.match(r"^(?:noncomputable\s+|public\s+|meta\s+)*section(?:\s+(\S+))?", l): ns.append(("sec", None)); k += 1; continue
        if re.match(r"^end(?:\s+\S+)?\s*$", l):
            if ns: ns.pop()
            k += 1; continue
        am = re.match(r"^@\[([^\]]*)\]\s*$", l)
        if am: pend_attr.append(am.group(1)); k += 1; continue
        m = DECL.match(l)
        if m and (m.group(4) or m.group(3) == "instance"):
            attrs = pend_attr + re.findall(r"@\[([^\]]*)\]", m.group(1)); pend_attr = []
            kind = m.group(3); name = m.group(4) or ""
            end = nxt[k]
            while end < n and not raw[end].strip(): end += 1  # (nxt is already a command start)
            seg = "\n".join(clean[k:nxt[k]])
            seg_noattr = re.sub(r"^(@\[(?:[^\[\]]|\[[^\]]*\])*\]\s*)*", "", seg)
            cut = depth0_find(seg_noattr, ":=")
            wh = re.search(r"\swhere\b", seg_noattr)
            if cut < 0 and wh: cut = wh.start()
            stmt = (seg_noattr if cut < 0 else seg_noattr[:cut]).strip()
            if name.startswith("_root_."): full = name[7:]
            else:
                pre = ".".join(x[1] for x in ns if x[0] == "ns")
                full = (pre + "." + name) if pre and name else name
            out.append({"fullname": full, "name": name, "kind": kind, "line": k + 1, "attrs": ",".join(attrs), "doc": doc,
                        "stmt": stmt[:2500], "body": seg, "private": "private" in (m.group(2) or ""),
                        "ns": ".".join(x[1] for x in ns if x[0] == "ns")})
            doc = None; k += 1; continue
        if CMD.match(l): doc = None
        k += 1
    return out

class Resolver:
    """Maps identifier tokens to PaperLib megatheorem / corollary declarations, using only modules visible through imports."""
    def __init__(self, pl, idx=None):
        """pl: paperlib.sqlite connection; idx (optional): paperidx.sqlite connection, whose mdecl/pimp tables are small copies of the
        megatheorem declarations and PaperLib import edges (much faster to load than scanning paperlib.sqlite)"""
        self.pl = pl; self.idx = None
        if idx is not None and idx.execute("select 1 from sqlite_master where name='mdecl'").fetchone(): self.idx = idx
        self.decl = {}        # fullname -> (module, mega, mega_cor, line, path)
        self.suffix = {}      # suffix -> [fullnames]
        q = ("select fullname, module, mega, cor, line, path from mdecl", self.idx) if self.idx else \
            ("select fullname, module, mega, mega_cor, line, path from decl where (mega=1 or mega_cor=1) and private=0", pl)
        for fn, mod, mega, cor, line, path in q[1].execute(q[0]):
            self.decl[fn] = (mod, mega, cor, line, path)
            parts = fn.split(".")
            for i in range(len(parts)): self.suffix.setdefault(".".join(parts[i:]), []).append(fn)
        self.imp = None; self._clos = {}
    def _imp(self):
        if self.imp is None:
            self.imp = {}
            c, q = (self.idx, "select module, dep from pimp") if self.idx else (self.pl, "select module, dep from imp where dep like 'PaperLib.%'")
            for m, d in c.execute(q): self.imp.setdefault(m, []).append(d)
        return self.imp
    def closure(self, mods):
        """PaperLib modules reachable from `mods` through imports (including themselves)"""
        imp = self._imp(); seen = set(); stack = [m for m in mods if m.startswith("PaperLib")]
        while stack:
            m = stack.pop()
            if m in seen: continue
            seen.add(m); stack.extend(imp.get(m, ()))
        return seen
    def closure_of(self, module):
        c = self._clos.get(module)
        if c is None: c = self._clos[module] = self.closure([module])
        return c
    def refs(self, text, vis, ns="", self_name=None, maxamb=3):
        """megatheorem / corollary names referenced in `text`, among modules in `vis`"""
        out = set()
        for t in set(TOKEN.findall(text)):
            t = t.rstrip(".")
            cands = self.suffix.get(t)
            if not cands and ns:
                # a token inside `namespace A.B` may refer to A.B.t or A.t
                parts = ns.split(".")
                for i in range(len(parts), 0, -1):
                    c = self.suffix.get(".".join(parts[:i]) + "." + t)
                    if c: cands = c; break
            if not cands: continue
            c = [x for x in cands if self.decl[x][0] in vis and x != self_name]
            if 0 < len(c) <= maxamb: out.update(c)
        return out


def norm_title(t):
    """search-friendly title: LaTeX accents (Erd\\H{o}s) and Unicode diacritics (Erdős) -> plain letters, math/TeX markup dropped"""
    import unicodedata
    t = re.sub(r"\\[`'^\"~=.Hckvu]\s*\{?\\?([A-Za-z])\}?", r"\1", t)
    t = re.sub(r"\\[A-Za-z]+\s*\{([^{}]*)\}", r"\1", t)
    t = t.replace("$", " ").replace("{", "").replace("}", "").replace("\\", "")
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
