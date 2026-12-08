"""Source-level theorem/lemma statement extractor + normalizer (no elaboration).
Output per declaration: raw statement, L1 (exact-normalized) and L2 (near-normalized) canonical strings, proof text.
"""
import re, os, sys, json, hashlib

CMD_START = re.compile(r"^(?:@\[|/--|/-!|theorem\b|lemma\b|def\b|abbrev\b|instance\b|class\b|structure\b|inductive\b|"
    r"example\b|end\b|namespace\b|section\b|open\b|variable\b|universe\b|#|attribute\b|set_option\b|local\b|scoped\b|"
    r"private\b|protected\b|noncomputable\b|macro|syntax\b|elab\b|notation\b|infix|prefix\b|postfix\b|alias\b|export\b|"
    r"import\b|mutual\b|omit\b|include\b|opaque\b|axiom\b|initialize\b|run_cmd\b|unsafe\b|partial\b|nonrec\b|"
    r"deriving\b|decreasing_by\b|termination_by\b|theorem_extra\b|public\b|meta\b|@\[)")
DECL = re.compile(r"^\s*(?:@\[(?:[^\[\]]|\[[^\]]*\])*\]\s*)*(?:(?:private|protected|nonrec|noncomputable|public|unsafe|partial)\s+)*(theorem|lemma)\s+([^\s:({\[⦃]+)")

def strip_comments(s):
    out = []; i = 0; n = len(s); depth = 0; instr = False
    while i < n:
        c = s[i]
        if depth == 0 and not instr:
            if s.startswith("--", i):
                j = s.find("\n", i); j = n if j < 0 else j
                out.append(" " * (j - i)); i = j; continue
            if s.startswith("/-", i):
                depth = 1; out.append("  "); i += 2; continue
            if c == '"':
                instr = True; out.append(c); i += 1; continue
            if c == "'" and i + 2 < n and s[i+2] == "'" : # char literal
                out.append("'_'"); i += 3; continue
            out.append(c); i += 1
        elif instr:
            if c == "\\" and i + 1 < n: out.append("  "); i += 2; continue
            if c == '"': instr = False
            out.append(c if c in '"\n' else " "); i += 1
        else:
            if s.startswith("/-", i): depth += 1; out.append("  "); i += 2
            elif s.startswith("-/", i): depth -= 1; out.append("  "); i += 2
            else: out.append("\n" if c == "\n" else " "); i += 1
    return "".join(out)

OPEN = "([{⦃⟨"; CLOSE = ")]}⦄⟩"
def find_depth0(text, pred):
    """yield index i of first char where pred(text,i) true at bracket depth 0; -1 if none"""
    d = 0
    for i, c in enumerate(text):
        if c in OPEN: d += 1
        elif c in CLOSE: d = max(0, d - 1)
        elif d == 0 and pred(text, i): return i
    return -1

def is_type_colon(t, i):
    return t[i] == ":" and t[i+1:i+2] != "=" and t[i-1:i] != ":" and t[i+1:i+2] != ":"
def is_assign(t, i): return t.startswith(":=", i)

def split_groups(h):
    """header text -> list of (kind, inner) groups; kind in '(', '{', '[', '⦃'"""
    groups = []; i = 0; n = len(h)
    while i < n:
        c = h[i]
        if c in "({[⦃":
            close = {"(": ")", "{": "}", "[": "]", "⦃": "⦄"}[c]
            d = 0; j = i
            while j < n:
                if h[j] in OPEN: d += 1
                elif h[j] in CLOSE:
                    d -= 1
                    if d == 0: break
                j += 1
            inner = h[i+1:j]
            if c == "{" and inner.startswith("{") and h[j+1:j+2] == "}":  # {{ }} strict implicit
                pass
            groups.append((c, inner)); i = j + 1
        else: i += 1
    return groups

IDENT = r"[^\W\d][\w']*[!?]?(?:\.[^\W\d][\w']*[!?]?)*(?:\.\d+)?"
TOK = re.compile(r"\s*(?:(" + IDENT + r")|(\d+(?:\.\d+)?)|(->|<-|<=|>=|!=|=>|:=|/\\|\\/|<->|\.\.|::|\|\||&&|\*\*|\S))")
ASCII_MAP = {"->": "→", "<-": "←", "<=": "≤", ">=": "≥", "!=": "≠", "=>": "↦", "/\\": "∧", "\\/": "∨", "<->": "↔", "**": "^", "λ": "fun", "⇒":"→", "↔":"↔"}
INTRO = set("∀ ∃ ∑ ∏ ⋃ ⋂ ⨆ ⨅ ∫ ∮ ⨁ ⨂ ∐ Σ Π ⨿".split()) | {"fun", "λ", "∃!", "Exists", "∀ᶠ"}
KEYWORDS = {"fun","λ","in","if","then","else","let","have","show","by","from","at","with","match","Type","Sort","Prop","True","False","do","this","where","forall","exists"}
MOD = set("ᶠ'!⁻⁺")

def tokenize(s):
    toks = []; pos = 0
    while True:
        m = TOK.match(s, pos)
        if not m: break
        pos = m.end()
        t = m.group(1) or m.group(2) or m.group(3)
        if m.group(1) is None and m.group(2) is None: t = ASCII_MAP.get(t, t)
        elif m.group(1) in ("λ",): t = "fun"
        toks.append(t)
    return toks

STOP_PRED = set("< ≤ > ≥ ≠ ∉ ⊆ ⊂ ⊇ ⊃ | ∣ ≡ = ≈ ∈".split())
def canon_tokens(toks, env, counter):
    """Replace variable idents by ('V', uid). env: name->uid (mutated for bound vars). Returns list of str / ('V',uid)."""
    out = []; i = 0; n = len(toks)
    while i < n:
        t = toks[i]
        if t in INTRO or t == "fun" or t == "∃!":
            out.append("fun" if t == "fun" else t)
            i += 1
            while i < n and toks[i] in MOD: out.append(toks[i]); i += 1  # modifiers
            # collect binder names
            names = []; d = 0; j = i; skiptype = False
            while j < n:
                u = toks[j]
                if u in ("(", "{", "⟨", "[", "⦃"):
                    d += 1; skiptype = False
                elif u in (")", "}", "⟩", "]", "⦄"):
                    d -= 1; skiptype = False
                    if d < 0: break
                elif d == 0 and u in (",", "↦", "→"): break
                elif u == ":" :
                    skiptype = True
                elif d == 0 and u in STOP_PRED:
                    # skip predicate until ',' at depth 0
                    dd = 0; k = j
                    while k < n:
                        if toks[k] in OPEN: dd += 1
                        elif toks[k] in CLOSE:
                            dd -= 1
                            if dd < 0: break
                        elif dd == 0 and toks[k] in (",", "↦"): break
                        k += 1
                    j = k; break
                elif skiptype and d == 0:
                    # type after ':' at depth 0 until ',' or '↦'
                    dd = 0; k = j
                    while k < n:
                        if toks[k] in OPEN: dd += 1
                        elif toks[k] in CLOSE:
                            dd -= 1
                            if dd < 0: break
                        elif dd == 0 and toks[k] in (",", "↦"): break
                        k += 1
                    j = k; break
                elif not skiptype and re.fullmatch(IDENT, u) and "." not in u and u not in KEYWORDS and not u[0].isdigit():
                    names.append((j, u))
                j += 1
            # emit binder region verbatim but with fresh uids for names
            for (_, nm) in names:
                counter[0] += 1; env[nm] = ("b", counter[0])
            # re-emit tokens i..j with substitution (they'll be handled by main loop for non-name tokens)
            # simply fall through: names now in env so main loop renames them
            continue
        if re.fullmatch(IDENT, t):
            base = t.split(".")[0]
            if base in env and t not in KEYWORDS:
                rest = t[len(base):]
                out.append(("V", env[base]))
                if rest: out.append(("F", rest[1:]))
            elif t in KEYWORDS: out.append(t)
            elif "." in t:
                parts = t.split(".")
                out.append(parts[-1] if not parts[-1].isdigit() else ".".join(parts[-2:]))
            else: out.append(t)
        else:
            out.append(t)
        i += 1
    return out

def render(items, order, swap_field=False, drop_kind=False):
    """items: list of tokens; order: dict uid->index (assigned in first appearance if missing)"""
    out = []; k = 0
    while k < len(items):
        it = items[k]
        if isinstance(it, tuple) and it[0] == "V":
            if it[1] not in order: order[it[1]] = len(order)
            v = "v%d" % order[it[1]]
            if swap_field and k + 1 < len(items) and isinstance(items[k+1], tuple) and items[k+1][0] == "F":
                out.append(items[k+1][1]); out.append(v); k += 2; continue
            out.append(v)
        elif isinstance(it, tuple) and it[0] == "F":
            out.append("." + it[1])
        else: out.append(it)
        k += 1
    return out

def post(s):
    s = re.sub(r"Type\s*(\*|_|u\b|v\b|w\b|u_\d|\d)?(\s*\+\s*\d)?", "Type", s)
    s = re.sub(r"Sort\s*(\*|_|u\b|v\b|w\b|u_\d)?", "Sort", s)
    return s

def parse_binder_group(kind, inner):
    """-> list of (kind, name or None, typestr)"""
    inner = inner.strip()
    if kind == "[":
        m = re.match(r"^(" + IDENT + r")\s*:(?!=)\s*(.*)$", inner, re.S)
        if m and "(" not in m.group(1): return [("[", None, m.group(2).strip())]
        return [("[", None, inner)]
    p = find_depth0(inner, is_type_colon)
    if p < 0:
        return [(kind, nm, "") for nm in inner.split() if nm]
    names = inner[:p].split(); ty = inner[p+1:].strip()
    ty = re.sub(r"\s*:=.*$", "", ty, flags=re.S) if ":=" in ty and find_depth0(ty, is_assign) >= 0 else ty
    return [(kind, nm, ty) for nm in names]

class Scope:
    def __init__(self, kind, name=""): self.kind = kind; self.name = name; self.vars = []

def analyze_file(path, text):
    src = strip_comments(text)
    lines = src.split("\n")
    n = len(lines)
    scopes = [Scope("root")]
    ns_stack = []   # parallel: namespaces pushed by 'namespace' (list of names)
    decls = []
    i = 0
    def cur_ns():
        return ".".join(s.name for s in scopes if s.kind == "namespace" and s.name)
    while i < n:
        ln = lines[i]
        if not ln.strip(): i += 1; continue
        mns = re.match(r"^\s*namespace\s+(\S+)", ln)
        if mns: scopes.append(Scope("namespace", mns.group(1))); i += 1; continue
        msec = re.match(r"^\s*(?:noncomputable\s+)?section\b\s*(\S*)", ln)
        if msec: scopes.append(Scope("section", msec.group(1))); i += 1; continue
        mend = re.match(r"^\s*end\b\s*(\S*)", ln)
        if mend and not ln.startswith("  "):
            if len(scopes) > 1: scopes.pop()
            i += 1; continue
        if re.match(r"^\s*variable\b", ln) and not ln.startswith(" "):
            j = i + 1
            while j < n and lines[j].strip() and not CMD_START.match(lines[j]) : j += 1
            vt = "\n".join(lines[i:j])[len("variable"):]
            for (k, inner) in split_groups(vt):
                scopes[-1].vars.extend(parse_binder_group(k, inner))
            i = j; continue
        m = DECL.match(ln)
        if m and (ln.startswith(("theorem","lemma","@[","private","protected","nonrec","noncomputable")) or ln.startswith("  ")):
            # find extent
            j = i + 1
            while j < n and not (lines[j] and not lines[j][0].isspace() and CMD_START.match(lines[j])):
                j += 1
            block = "\n".join(lines[i:j])
            decls.append((i + 1, m.group(1), m.group(2), block, [list(s.vars) for s in scopes], cur_ns()))
            i = j; continue
        i += 1
    return decls

def split_decl(block, kind_kw):
    # after name
    m = DECL.match(block)
    rest = block[m.end():]
    # statement ends at depth-0 ':=' or line-start '|' / 'where'
    pe = find_depth0(rest, is_assign)
    pw = re.search(r"\n\s*\|[^\n]*(?:=>|↦)", rest); pw = pw.start() if pw else -1
    pwh = re.search(r"\n\s*where\b", rest); pwh = pwh.start() if pwh else -1
    cands = [p for p in (pe, pw, pwh) if p >= 0]
    if cands:
        end = min(cands)
        stmt = rest[:end]; proof = rest[end:]
    else:
        stmt, proof = rest, ""
    return stmt, proof

UNIV = re.compile(r"^\s*\.\{[^}]*\}")
def make_record(path, lineno, kw, name, block, scope_vars, ns):
    stmt, proof = split_decl(block, kw)
    stmt = UNIV.sub("", stmt)
    pt = find_depth0(stmt, is_type_colon)
    if pt < 0: hdr, concl = stmt, ""
    else: hdr, concl = stmt[:pt], stmt[pt+1:]
    own = []
    for (k, inner) in split_groups(hdr): own.extend(parse_binder_group(k, inner))
    # included section variables: mentioned in statement; closure via instance binders / types
    allvars = [v for sc in scope_vars for v in sc]
    stmt_toks = set(t.split(".")[0] for t in tokenize(stmt))
    own_names = set(nm for (_, nm, _) in own if nm)
    chosen = []
    mentioned = set(stmt_toks)
    changed = True; inc = [False] * len(allvars)
    while changed:
        changed = False
        for idx, (k, nm, ty) in enumerate(allvars):
            if inc[idx]: continue
            tyt = set(t.split(".")[0] for t in tokenize(ty))
            if nm is not None and nm in mentioned and nm not in own_names:
                inc[idx] = True
            elif nm is None and k == "[" and tyt and all((t in mentioned or not (t in {v[1] for v in allvars if v[1]})) for t in tyt) and any(t in mentioned for t in tyt):
                inc[idx] = True
            else: continue
            changed = True; mentioned |= tyt
    pre = [v for idx, v in enumerate(allvars) if inc[idx]]
    binders = pre + own
    # unique header names -> uid
    env = {}; counter = [0]
    for (k, nm, ty) in binders:
        if nm and nm != "_":
            counter[0] += 1; env[nm] = ("h", counter[0])
    # per-part canonical items
    parts = []   # (kind, items)
    for (k, nm, ty) in binders:
        items = canon_tokens(tokenize(ty), dict(env), counter) if ty else []
        parts.append((k, nm, items))
    concl_items = canon_tokens(tokenize(concl), dict(env), counter)
    # L1: flattened ordered, with kinds
    order = {}
    l1 = []
    for (k, nm, items) in parts:
        if nm and nm != "_" and k != "[" and items and False: pass
        # binder name occurrence: emit var for named binders (so that binder use positions line up)
        namev = [("V", env[nm])] if (nm and nm != "_" and k != "[") else []
        l1.append(k); l1.extend(render(namev, order)); l1.append(":"); l1.extend(render(items, order)); l1.append(";")
    l1.append("⊢"); l1.extend(render(concl_items, order))
    L1 = post(" ".join(l1))
    # L2: drop kinds, drop type-var binders, drop names, sort hyps; rename by conclusion first
    # conclusion first
    order2 = {}
    c2 = render(concl_items, order2, swap_field=True)
    hyp_parts = []
    for (k, nm, items) in parts:
        s0 = " ".join(render(items, dict(order2), swap_field=True))
        if re.fullmatch(r"(Type|Sort)( \S+)?", post(s0).strip()) or s0.strip() in ("", "Type", "Sort", "Type*", "Sort*"):
            continue  # pure type-variable binder (or untyped)
        hyp_parts.append(items)
    # sort by rendering with unmapped vars as '_'
    def key_of(items):
        tmp = []
        for it in items:
            if isinstance(it, tuple) and it[0] == "V": tmp.append("v%d" % order2[it[1]] if it[1] in order2 else "_")
            elif isinstance(it, tuple): tmp.append("." + it[1])
            else: tmp.append(it)
        return " ".join(tmp)
    hyp_parts.sort(key=key_of)
    l2 = []
    for items in hyp_parts:
        l2.extend(render(items, order2, swap_field=True)); l2.append(";")
    l2.append("⊢"); l2.extend(c2)
    L2 = post(" ".join(l2))
    ntok = len(post(" ".join(render(concl_items, {}, swap_field=True) + [t for (_, _, it) in parts for t in render(it, {}, swap_field=True)])).split())
    ptoks = tokenize(proof)
    has_sorry = bool(re.search(r"\bsorry\b", proof)) or ("sorry" in stmt)
    return dict(name=name, fullname=((ns + "." + name) if ns and not name.startswith("_root_") else name.replace("_root_.", "")),
                line=lineno, kw=kw, stmt=" ".join(stmt.split())[:1500], l1=L1, l2=L2, ntok=ntok, sorry=int(has_sorry),
                proof=" ".join(ptoks[:400]), nprooftok=len(ptoks))

def analyze_path(path):
    try:
        text = open(path, errors="ignore").read()
    except Exception:
        return []
    recs = []
    for (lineno, kw, name, block, sv, ns) in analyze_file(path, text):
        try:
            r = make_record(path, lineno, kw, name, block, sv, ns)
        except Exception as e:
            continue
        recs.append(r)
    return recs

if __name__ == "__main__":
    for r in analyze_path(sys.argv[1])[:int(sys.argv[2]) if len(sys.argv) > 2 else 5]:
        print(json.dumps(r, ensure_ascii=False, indent=1))
