"""Build $VERDICT_DATA/pldoc.sqlite: FTS5 over PaperLib theorem docstrings (rowid = decl id). title = the bold **...** headline if present.
  python3 build_docidx.py
"""
import sqlite3, re, time, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import PLDB, DOCIDX, VERDICT_DATA

def main():
    if not os.path.isfile(PLDB):
        sys.exit(f"PaperLib index not found: {PLDB} (set PAPERLIB_DB or PAPERLIB_HOME)")
    os.makedirs(os.path.dirname(DOCIDX) or ".", exist_ok=True)
    t = time.time()
    src = sqlite3.connect(f"file:{PLDB}?mode=ro", uri=True)
    if os.path.exists(DOCIDX): os.remove(DOCIDX)
    o = sqlite3.connect(DOCIDX)
    o.execute("create virtual table d using fts5(title, doc, tokenize='unicode61 remove_diacritics 2')")
    B = re.compile(r"\*\*(.{3,160}?)\*\*")
    def rows():
        for i, doc in src.execute("select id, doc from decl where kind in ('theorem','lemma','megatheorem') and private=0 and doc is not null and length(doc)>20"):
            m = B.search(doc[:400]); yield (i, m.group(1) if m else "", doc[:1500])
    o.executemany("insert into d(rowid, title, doc) values (?,?,?)", rows()); o.commit()
    o.execute("insert into d(d) values('optimize')"); o.commit()
    print(o.execute("select count(*) from d").fetchone()[0], "rows ->", DOCIDX, f"({time.time()-t:.1f}s)")

if __name__ == "__main__":
    main()
