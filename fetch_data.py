#!/usr/bin/env python3
"""Fetch the small sample corpus (idempotent, read-only against remote sources).
  1. Mathlib slice from GitHub raw (pinned commit)
  2. arXiv abstracts via the arXiv API
  3. R Schlafly's own write-ups from schlafly1/sphere-packing (via `gh api`, read only)
"""
import json, os, re, sys, time, urllib.request, urllib.parse, subprocess
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")

MATHLIB_SHA = open(os.path.join(HERE, "data", "mathlib_sha.txt")).read().strip()
MATHLIB_FILES = """
NumberTheory/Wilson NumberTheory/SumTwoSquares NumberTheory/SumFourSquares NumberTheory/Fermat
NumberTheory/LucasLehmer NumberTheory/Divisors NumberTheory/Bertrand NumberTheory/PrimeCounting
NumberTheory/Multiplicity NumberTheory/FLT/Four NumberTheory/Pell NumberTheory/Harmonic/Int
NumberTheory/LegendreSymbol/Basic NumberTheory/LegendreSymbol/QuadraticReciprocity
Data/Nat/Prime/Basic Data/Nat/Prime/Infinite Data/Nat/Prime/Factorial Data/Nat/Totient
Data/Nat/Choose/Basic Data/Nat/Choose/Sum Data/Nat/Choose/Central Data/Nat/Choose/Vandermonde
Data/Nat/Fib/Basic Data/Nat/Factorial/Basic Data/Nat/Squarefree
Combinatorics/Pigeonhole Combinatorics/Hall/Basic Combinatorics/Schnirelmann
Combinatorics/Derangements/Basic Combinatorics/Enumerative/Catalan/Basic
Combinatorics/SetFamily/LYM Combinatorics/SetFamily/Kleitman Combinatorics/SetFamily/Shadow
Combinatorics/Additive/CauchyDavenport Combinatorics/Additive/ErdosGinzburgZiv
Combinatorics/Extremal/RuzsaSzemeredi Combinatorics/Additive/Corner/Roth
Combinatorics/SimpleGraph/Acyclic Combinatorics/SimpleGraph/Bipartite
Combinatorics/SimpleGraph/Clique Combinatorics/SimpleGraph/Coloring/Vertex
Combinatorics/Young/YoungDiagram Combinatorics/Hindman
Analysis/SpecialFunctions/Stirling
""".split()

def get(url, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "mathsearch-prototype/0.1"})
            return urllib.request.urlopen(req, timeout=60).read()
        except Exception as e:
            print("retry", url, e, file=sys.stderr); time.sleep(3 * (i + 1))
    raise RuntimeError(url)

def fetch_mathlib():
    for f in MATHLIB_FILES:
        path = f"Mathlib/{f}.lean"
        out = os.path.join(RAW, "mathlib", path.replace("/", "__"))
        if os.path.exists(out): continue
        data = get(f"https://raw.githubusercontent.com/leanprover-community/mathlib4/{MATHLIB_SHA}/{path}")
        open(out, "wb").write(data); print("mathlib", path, len(data))

ARXIV_CATS = [("math.NT", 60), ("math.CO", 60), ("math.MG", 30), ("math.AG", 25), ("math.PR", 25), ("math.FA", 20), ("math.DS", 20)]
# NOTE: export.arxiv.org/api/query returned 403/500 from the box, so we use arXiv's
# official OAI-PMH endpoint (oaipmh.arxiv.org), which works and returns title/abstract/authors.
def fetch_arxiv():
    out = os.path.join(RAW, "arxiv.json")
    if os.path.exists(out): return
    import datetime
    items = {}
    OAI = "{http://www.openarchives.org/OAI/2.0/}"; AX = "{http://arxiv.org/OAI/arXiv/}"
    for cat, n in ARXIV_CATS:
        oai_set = "math:math:" + cat.split(".")[1]
        got = 0; day = datetime.date(2026, 11, 24)
        while got < n and day > datetime.date(2026, 10, 1):
            q = urllib.parse.urlencode({"verb": "ListRecords", "set": oai_set, "metadataPrefix": "arXiv",
                                        "from": day.isoformat(), "until": day.isoformat()})
            root = ET.fromstring(get("https://oaipmh.arxiv.org/oai?" + q))
            for r in root.iter(OAI + "record"):
                m = r.find(f"{OAI}metadata/{AX}arXiv")
                if m is None: continue
                aid = "http://arxiv.org/abs/" + m.find(AX + "id").text
                if aid in items or got >= n: continue
                authors = []
                for a in m.iter(AX + "author"):
                    authors.append(" ".join(filter(None, [a.findtext(AX + "forenames"), a.findtext(AX + "keyname")])))
                items[aid] = dict(
                    id=aid, title=" ".join(m.findtext(AX + "title").split()),
                    abstract=" ".join(m.findtext(AX + "abstract").split()),
                    authors=authors, category=cat, published=m.findtext(AX + "created"))
                got += 1
            day -= datetime.timedelta(days=1); time.sleep(3.5)
        print("arxiv", cat, got)
    json.dump(list(items.values()), open(out, "w"), indent=1)

OWN_REPO = "schlafly1/sphere-packing"
OWN_FILES = """manuscripts/n234-triangles.md manuscripts/n5-triangles.md manuscripts/squares.md
docs/squares/N4_PROOF.md docs/squares/N4_THEOREM.md docs/squares/N3_PROOF.md docs/N8_CLASSIFICATION.md
lean/SphereTriangles/N8Octahedron.lean lean/SphereTriangles/Symmetry.lean lean/SphereTriangles/Theorem.lean
lean/SphereTriangles/SeparationBound.lean lean/SphereTriangles/N3Rigidity.lean lean/NGonN3/Rigidity.lean
lean/SphereTriangles/N4Unique.lean""".split()
def fetch_own():
    sha = subprocess.check_output(["gh", "api", f"repos/{OWN_REPO}/commits/HEAD", "--jq", ".sha"], text=True).strip()
    open(os.path.join(RAW, "own", "_sha.txt"), "w").write(sha)
    for f in OWN_FILES:
        out = os.path.join(RAW, "own", f.replace("/", "__"))
        if os.path.exists(out): continue
        data = subprocess.check_output(["gh", "api", f"repos/{OWN_REPO}/contents/{f}?ref={sha}",
                                        "-H", "Accept: application/vnd.github.raw"])
        open(out, "wb").write(data); print("own", f, len(data))

if __name__ == "__main__":
    fetch_mathlib(); fetch_arxiv(); fetch_own()
