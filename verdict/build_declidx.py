"""Build $VERDICT_DATA/declidx.sqlite: (id, repo, fullname, path, line, kw, sorry) from decls.sqlite.
  python3 build_declidx.py
"""
import sqlite3, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import DECLS, IDX, VERDICT_DATA

def main():
    if not os.path.isfile(DECLS):
        sys.exit(f"declaration index not found: {DECLS} (set DECLS_SQLITE; see README)")
    os.makedirs(os.path.dirname(IDX) or ".", exist_ok=True)
    t = time.time()
    c = sqlite3.connect(DECLS)
    if os.path.exists(IDX): os.remove(IDX)
    o = sqlite3.connect(IDX)
    o.execute("create table d(id integer primary key, repo, fullname, path, line, kw, sorry)")
    o.executemany("insert into d values (?,?,?,?,?,?,?)", c.execute("select id,repo,fullname,path,line,kw,sorry from decl"))
    o.execute("create index dfn on d(fullname)"); o.commit()
    print(o.execute("select count(*) from d").fetchone()[0], "rows ->", IDX, f"({time.time()-t:.1f}s)")

if __name__ == "__main__":
    main()
