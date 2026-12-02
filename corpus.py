"""Parsers turning the raw sample files into uniform item dicts."""
import glob, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
MATHLIB_SHA = open(os.path.join(HERE, "data", "mathlib_sha.txt")).read().strip()
OWN_SHA = open(os.path.join(RAW, "own", "_sha.txt")).read().strip()

KW = r"(theorem|lemma|def|abbrev|structure|class|inductive|instance|axiom)"
DECL_RE = re.compile(r"^(?:@\[[^\]]*\]\s*)?(?:(?:protected|private|noncomputable|nonrec|unsafe|partial)\s+)*" + KW + r"\s+([^\s:({\[⦃]+)?")
STOP_RE = re.compile(r"(:=|^\s*where\b|^\s*\|\s|^\s*deriving\b|^\s*termination_by|^\s*decreasing_by)")


def split_name(name: str) -> str:
    """Nat.sub_one_lt_of_le -> 'nat sub one lt of le' (helps keyword + embedding search)."""
    parts = re.split(r"[._']+", name)
    out = []
    for p in parts:
        out += re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", p) or [p]
    return " ".join(w.lower() for w in out)


def parse_lean(text: str, path: str, base_blob_url: str, docs_base: str | None):
    lines = text.split("\n")
    items, ns_stack = [], []
    # module docstring title/summary
    module_title, module_summary = "", ""
    m = re.search(r"/-!\s*(.*?)-/", text, re.S)
    if m:
        body = m.group(1).strip()
        t = re.match(r"#\s+(.+)", body)
        module_title = t.group(1).strip() if t else ""
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip() and not p.strip().startswith("#")]
        module_summary = re.sub(r"\s+", " ", paras[0])[:400] if paras else ""
    module = path[:-5].replace("/", ".")
    for i, line in enumerate(lines):
        s = line.strip()
        mm = re.match(r"namespace\s+(\S+)", s)
        if mm: ns_stack.append(("ns", mm.group(1))); continue
        if re.match(r"section\b", s): ns_stack.append(("sec", None)); continue
        if re.match(r"end\b", s):
            if ns_stack: ns_stack.pop()
            continue
        if line.startswith((" ", "\t")):  # only top-level decls
            continue
        mm = DECL_RE.match(line)
        if not mm: continue
        kind, name = mm.group(1), mm.group(2)
        if not name or "private" in line.split(kind)[0]: continue
        if kind == "instance" and name.startswith(("(", "{")): continue
        ns = ".".join(n for k, n in ns_stack if k == "ns" and n)
        full = name[len("_root_."):] if name.startswith("_root_.") else (f"{ns}.{name}" if ns else name)
        # docstring: walk back over attribute / blank lines
        j = i - 1
        while j >= 0 and (lines[j].strip() == "" or lines[j].strip().startswith("@[")): j -= 1
        doc = ""
        if j >= 0 and lines[j].rstrip().endswith("-/"):
            k = j
            while k >= 0 and "/-" not in lines[k]: k -= 1
            if k >= 0 and lines[k].lstrip().startswith("/--") and j - k < 60:
                doc = "\n".join(lines[k:j + 1])
                doc = re.sub(r"^\s*/--\s?|\s*-/\s*$", "", doc).strip()
        # statement
        stmt = []
        for k in range(i, min(i + 25, len(lines))):
            seg = lines[k]
            if k > i and (seg.strip() == "" or DECL_RE.match(seg)): break
            cut = STOP_RE.search(seg) if k > i or kind in ("theorem", "lemma", "def", "abbrev", "instance") else None
            if cut and not (k == i and cut.group(0).startswith(("|", " "))):
                stmt.append(seg[:cut.start()]); break
            stmt.append(seg)
        statement = re.sub(r"\s+", " ", " ".join(stmt)).strip()
        statement = re.sub(r"^(@\[[^\]]*\]\s*)", "", statement)[:1500]
        items.append(dict(
            kind="lean-" + ("theorem" if kind in ("theorem", "lemma") else kind), name=full,
            title=module_title or module, statement=statement, doc=doc,
            source_url=f"{base_blob_url}/{path}#L{i + 1}",
            docs_url=(f"{docs_base}/{path[:-5]}.html#{full}" if docs_base else ""),
            module=module, context=module_summary, named=" ; ".join(re.findall(r"\*\*(.+?)\*\*", doc))))
    return items


def mathlib_items():
    out = []
    for f in sorted(glob.glob(f"{RAW}/mathlib/*.lean")):
        path = os.path.basename(f).replace("__", "/")
        out += [dict(it, source="mathlib") for it in parse_lean(
            open(f, encoding="utf-8").read(), path,
            f"https://github.com/leanprover-community/mathlib4/blob/{MATHLIB_SHA}",
            "https://leanprover-community.github.io/mathlib4_docs")]
    return out


def arxiv_items():
    out = []
    for a in json.load(open(f"{RAW}/arxiv.json")):
        out.append(dict(source="arxiv", kind="arxiv-abstract", name=a["title"], title=a["title"], statement="",
                        doc=a["abstract"], source_url=a["id"], docs_url="", module=a["category"],
                        context=", ".join(a["authors"][:4]) + f" ({a['published']})", named=""))
    return out


def md_chunks(text, path, blob_url, maxlen=1800):
    """Split markdown on headings, then on paragraphs to <= maxlen chars."""
    lines = text.split("\n")
    sections, cur, heads, start = [], [], [], 0
    in_code = False
    def flush():
        if cur: sections.append((list(heads), start, "\n".join(cur)))
    for i, l in enumerate(lines):
        if l.startswith("```"): in_code = not in_code
        h = re.match(r"(#{1,4})\s+(.*)", l) if not in_code else None
        if h:
            flush(); cur = []; start = i + 1
            heads[:] = heads[:len(h.group(1)) - 1] + [h.group(2).strip()]
        cur.append(l)
    flush()
    out = []
    for heads, st, body in sections:
        body = re.sub(r"^(#{1,6}\s.*\n)+", "", body.strip() + "\n").strip()
        paras, buf = re.split(r"\n\s*\n", body), ""
        pieces = []
        for p in paras:
            if len(buf) + len(p) > maxlen and buf: pieces.append(buf); buf = ""
            buf += ("\n\n" if buf else "") + p
        if buf: pieces.append(buf)
        for n, piece in enumerate(pieces):
            if len(piece) < 250: continue
            title = " > ".join(heads) or os.path.basename(path)
            out.append(dict(source="own-sphere-packing", kind="writeup", name=title + (f" (part {n+1})" if len(pieces) > 1 else ""),
                            title=title, statement="", doc=piece, source_url=f"{blob_url}/{path}#L{st + 1}",
                            docs_url="", module=path, context="", named=""))
    return out


def own_items():
    out = []
    blob = f"https://github.com/schlafly1/sphere-packing/blob/{OWN_SHA}"
    for f in sorted(glob.glob(f"{RAW}/own/*")):
        if f.endswith("_sha.txt"): continue
        path = os.path.basename(f).replace("__", "/")
        text = open(f, encoding="utf-8").read()
        if path.endswith(".md"): out += md_chunks(text, path, blob)
        elif path.endswith(".lean"):
            out += [dict(it, source="own-sphere-packing") for it in parse_lean(text, path, blob, None)]
    return out


def all_items():
    return mathlib_items() + arxiv_items() + own_items()


if __name__ == "__main__":
    import collections
    its = all_items()
    print(len(its), collections.Counter((i["source"], i["kind"]) for i in its))
    for i in its[:3] + its[600:602]:
        print(json.dumps(i, indent=1)[:900])
