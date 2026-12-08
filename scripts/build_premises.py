"""Build PREMISES_SQLITE (FTS5) from DECLS_SQLITE. Same layout the verdict search uses.
  python3 scripts/build_premises.py
"""
import sqlite3, os, sys, re
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import DECLS, FTS

EXCL = ("atlas-lean", "NavierStokesAndEuler", "LeanCore")

def main():
    if not os.path.isfile(DECLS):
        sys.exit(f"declaration index not found: {DECLS}")
    os.makedirs(os.path.dirname(FTS) or ".", exist_ok=True)
    if os.path.exists(FTS): os.remove(FTS)
    c = sqlite3.connect(FTS); c.execute(f"attach ? as s", (DECLS,))
    c.execute("create virtual table p using fts5(fullname, nametok, stmt, repo UNINDEXED, path UNINDEXED, line UNINDEXED, tokenize='unicode61')")
    rows = c.execute("select fullname, stmt, repo, path, line from s.decl where stmt is not null and repo not in ({})".format(
        ",".join("?" * len(EXCL))), EXCL).fetchall()
    c.executemany("insert into p values (?,?,?,?,?,?)",
                  [(f, " ".join(re.split(r"[._]", f or "")), (s or "")[:1500], r, pa, l) for f, s, r, pa, l in rows])
    c.commit(); print(len(rows), "rows ->", FTS)

if __name__ == "__main__":
    main()
