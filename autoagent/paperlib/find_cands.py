"""Scan sparse-checked-out papers (fp-2025/2026) for short `:= by` theorems whose proof uses PaperLib decls -> cands.json"""
import os, re, json, sqlite3, glob, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PLDB, PAPERLIB_HOME, PL
DB = PLDB; PL_REV = "73c76b4ba5589d4214cc55baeacc7d3984d29c86"
c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
full = {}
for f, mod, kind, mega, cor in c.execute("select fullname, module, kind, mega, mega_cor from decl where private=0 and kind in ('theorem','lemma','megatheorem','def','abbrev')"):
    full[f] = (mod, kind, mega, cor)
print("pl names", len(full), flush=True)
decl_re = re.compile(r"^(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)?(theorem|lemma)\s+(\S+)")
out = []
for root in [os.path.join(PAPERLIB_HOME, "fp-2026", "arxiv"), os.path.join(PAPERLIB_HOME, "fp-2025", "arxiv")]:
    for pd in sorted(glob.glob(root + "/*")):
        try: man = json.load(open(pd + "/lake-manifest.json"))
        except Exception: continue
        rev = [p["rev"] for p in man["packages"] if p["name"] == "PaperLib"]
        if rev != [PL_REV]: continue
        for f in glob.glob(pd + "/Papers/**/*.lean", recursive=True):
            L = open(f, encoding="utf-8").read().split("\n")
            imps = [m.group(1) for l in L[:80] for m in [re.match(r"^(?:public\s+)?(?:meta\s+)?import\s+(\S+)", l)] if m]
            local = [x for x in imps if x.startswith("Papers.")]
            ns = []; opens = set()
            for i, l in enumerate(L):
                m = re.match(r"^namespace\s+(\S+)", l)
                if m: ns.append(m.group(1)); continue
                m = re.match(r"^open\s+(.*)$", l)
                if m and not l.rstrip().endswith(" in"): opens.update(x for x in m.group(1).split() if x not in ("scoped", "in")); continue
                m = decl_re.match(l)
                if not m: continue
                j = i
                while j < len(L) and j < i + 30 and not L[j].rstrip().endswith(":= by"): j += 1
                if j >= len(L) or not L[j].rstrip().endswith(":= by"): continue
                k = j + 1
                while k < len(L) and (L[k].startswith(" ") or (L[k].strip() == "" and k + 1 < len(L) and L[k + 1].startswith(" "))): k += 1
                proof = [x for x in L[j + 1:k] if x.strip()]
                if not (2 <= len(proof) <= 15): continue
                toks = set(re.findall(r"[A-Za-z_][\w.'₀-₉!?]*", "\n".join(proof)))
                pres = [".".join(ns[:q]) for q in range(len(ns), 0, -1)] + sorted(opens)
                used = set()
                for t in toks:
                    for cand in [t] + [p + "." + t for p in pres]:
                        if cand in full and full[cand][0].startswith("PaperLib."): used.add(cand); break
                if not used: continue
                hdr = "\n".join(L[i:j + 1])
                out.append({"paper": pd, "file": f, "line": i + 1, "name": m.group(2), "proof_lines": len(proof), "n_local_imports": len(local),
                            "n_imports": len(imps), "used": sorted(used), "mega": [u for u in used if full[u][2] or full[u][3]], "header": hdr[:600]})
json.dump(out, open(os.path.join(PL, "goals", "cands.json"), "w"), indent=1)
print(len(out), "cands;", len({o['paper'] for o in out}), "papers;", sum(1 for o in out if o["n_local_imports"] == 0), "with no local imports")
