"""Build paper goals goals/Pxx.json + $PAPERLIB_PROJ/AutoPre/Pxx.lean from goals/pick.json (and extra PaperLib-internal goals).
Reuses split/scope logic from copilot/tools/make_goals.py (copied: that script runs on import)."""
import json, re, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from pl_lean import P, PL, lake_build, run_lean
from config import PAPERLIB_HOME
decl_re = re.compile(r"^(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)?(theorem|lemma)\s+(\S+)")
def split_decl(text, name):
    L = text.split("\n")
    for i, l in enumerate(L):
        m = decl_re.match(l)
        if m and m.group(2) == name:
            j = i
            while not L[j].rstrip().endswith(":= by"):
                j += 1
                if j >= len(L) or not L[j].strip() or decl_re.match(L[j]): raise KeyError("no := by for " + name)
            k = j + 1
            while k < len(L) and (L[k].startswith(" ") or L[k].strip() == ""):
                if L[k].strip() == "" and (k + 1 >= len(L) or not L[k + 1].startswith(" ")): break
                k += 1
            pre = L[:i]
            while pre and pre[-1].strip().startswith("@["): pre.pop()
            hdr_extra = []
            if i > 0 and L[i - 1].rstrip().endswith(" in") and L[i - 1].startswith("open"): hdr_extra = [L[i - 1]]
            hdr = "\n".join(hdr_extra + L[i:j + 1]); hdr = re.sub(r"^@\[[^\]]*\]\s*", "", hdr); hdr = re.sub(r"^private\s+", "", hdr)
            return "\n".join(pre) + "\n", hdr, [x for x in L[j + 1:k] if x.strip()]
    raise KeyError(name)
def scope_state(prefix):
    stack = [["<root>", []]]; L = prefix.split("\n"); i = 0; in_comment = 0
    while i < len(L):
        l = L[i]; s = l.strip()
        in_comment += l.count("/-") - l.count("-/")
        if in_comment > 0 or l.startswith(" ") or not s: i += 1; continue
        m = re.match(r"^(?:noncomputable\s+)?(namespace|section)\b\s*(\S*)", s)
        if m:
            stack.append([(m.group(1), m.group(2), s), []])
        elif re.match(r"^end\b", s) and len(stack) > 1: stack.pop()
        elif re.match(r"^(open|variable|universe|set_option|local notation|notation|attribute \[local)", s) and not s.endswith(" in"):
            cmd = [l]; j = i + 1
            while j < len(L) and L[j].startswith(" ") and L[j].strip(): cmd.append(L[j]); j += 1
            stack[-1][1].append("\n".join(cmd)); i = j; continue
        i += 1
    closers = [f"end {fr[0][1]}".strip() for fr in reversed(stack[1:])]
    reopen = []
    for fr in stack:
        if fr[0] != "<root>": reopen.append(fr[0][2])
        reopen += [c for c in fr[1] if not c.startswith("notation")]
    return closers, "\n".join(reopen)
def strip_module(txt):
    out = []
    for l in txt.split("\n"):
        s = l.strip()
        if s == "module": continue
        if re.match(r"^(@\[expose\]\s*)?public\s+(noncomputable\s+)?section\s*$", s):
            if "noncomputable" in s: out.append("noncomputable section")
            continue
        l = re.sub(r"^(public\s+)?(meta\s+)?import\s+(all\s+)?", "import ", l)
        l = re.sub(r"^(@\[[^\]]*\]\s*)?private\s+", lambda m: (m.group(1) or ""), l)
        l = re.sub(r"^public\s+(?=(theorem|lemma|def|abbrev|instance|structure|class|noncomputable))", "", l)
        out.append(l)
    return "\n".join(out)
def peel(pre):
    L = pre.rstrip("\n").split("\n"); mods = []
    while L:
        s = L[-1].strip()
        if not s or s.startswith("--") or s.startswith("@["): L.pop(); continue
        if s.endswith(" in") and not L[-1].startswith(" "): mods.insert(0, L.pop()); continue
        if s.endswith("-/"):
            j = len(L) - 1
            while j >= 0 and "/-" not in L[j]: j -= 1
            if j >= 0 and L[j].lstrip().startswith("/--"): del L[j:]; continue
        break
    return "\n".join(L) + "\n", mods
def build_goal(gid, src_file, name, paper_dir=None, kind="paper", extra=None):
    text = open(src_file, encoding="utf-8").read()
    pre, hdr, proof = split_decl(text, name)
    if paper_dir:  # copy paper-local modules into proj/Papers/
        for d in os.listdir(paper_dir + "/Papers"):
            dst = P + "Papers/" + d
            if not os.path.exists(dst): shutil.copytree(paper_dir + "/Papers/" + d, dst)
    pre, mods = peel(strip_module(pre))
    if mods: hdr = "\n".join(m for m in mods if m.strip() not in hdr) + "\n" + hdr
    closers, reopen = scope_state(pre)
    body = re.sub(r"(?m)^import .*\n?", "", pre); imports = re.findall(r"(?m)^import .*$", pre)
    open(P + f"AutoPre/{gid}.lean", "w").write("\n".join(imports) + "\n" + body + "\n" + "\n".join(closers) + "\n")
    g = {"id": gid, "kind": kind, "file": src_file.replace(PAPERLIB_HOME, "").lstrip("/"), "name": name, "prefix": pre, "header": hdr,
         "orig_proof": "\n".join(proof), "orig_lines": len(proof), "reopen": reopen, "pre_module": f"AutoPre.{gid}", "imports": imports}
    if extra: g.update(extra)
    return g
if __name__ == "__main__":
    picks = json.load(open(PL + "goals/pick.json")); ids = sys.argv[1:]
    for x in picks:
        if ids and x["gid"] not in ids: continue
        try: g = build_goal(x["gid"], x["file"], x["name"], x["paper"], extra={"pl_used": x["subst"], "paper": x["paper"].split("/fp-")[1]})
        except Exception as e: print(x["gid"], "SPLIT FAIL", e); continue
        ok, out, dt = lake_build([g["pre_module"]])
        g["pre_ok"] = ok; g["pre_secs"] = dt
        json.dump(g, open(PL + f"goals/{g['id']}.json", "w"), indent=1)
        print(g["id"], g["name"], "pre build", ok, dt, "" if ok else out[-1500:], flush=True)
