"""Add moddoc(module, path, doc, mains) table: first /-! ... -/ block of each PaperLib file + backticked names listed in it."""
import os, re, sqlite3
from concurrent.futures import ProcessPoolExecutor
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PAPERLIB_HOME, PLDB
ROOT = os.path.join(PAPERLIB_HOME, "fp") + os.sep; DB = PLDB
def one(path):
    try: s = open(ROOT + path, encoding="utf-8").read(40000)
    except Exception: return None
    m = re.search(r"/-!(.*?)-/", s, re.S)
    doc = " ".join(m.group(1).split()) if m else ""
    mains = sorted(set(re.findall(r"`([A-Za-z_][\w.'₀-₉]*)`", doc)))
    return path[:-5].replace("/", "."), path, doc[:3000], " ".join(mains)
if __name__ == "__main__":
    c = sqlite3.connect(DB)
    paths = [r[0] for r in c.execute("select distinct path from decl")]
    with ProcessPoolExecutor(6) as ex: rows = [r for r in ex.map(one, paths, chunksize=500) if r]
    c.execute("drop table if exists moddoc"); c.execute("create table moddoc(module primary key, path, doc, mains)")
    c.executemany("insert into moddoc values (?,?,?,?)", rows); c.commit()
    print(len(rows), sum(1 for r in rows if r[2]), sum(len(r[3].split()) for r in rows))
