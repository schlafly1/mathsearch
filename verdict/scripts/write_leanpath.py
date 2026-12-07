"""Write $PAPERLIB_HOME/leanpath.txt from `lake env printenv LEAN_PATH` in the PaperLib project.
  python3 scripts/write_leanpath.py
"""
import os, sys, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from config import PAPERLIB_PROJ, LAKE_CONFIG, LAKE_CACHE_DIR, LEANPATH_FILE, PAPERLIB_HOME

def main():
    if not os.path.isdir(PAPERLIB_PROJ):
        sys.exit(f"PaperLib Lake project not found: {PAPERLIB_PROJ}")
    env = dict(os.environ, PATH=os.path.expanduser("~/.elan/bin:") + os.environ.get("PATH", ""),
               LAKE_CONFIG=LAKE_CONFIG, LAKE_CACHE_DIR=LAKE_CACHE_DIR, LAKE_ARTIFACT_CACHE="true",
               RUST_MIN_STACK="8388608")
    r = subprocess.run(["lake", "env", "printenv", "LEAN_PATH"], cwd=PAPERLIB_PROJ, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"lake env printenv LEAN_PATH failed:\n{r.stdout}\n{r.stderr}")
    os.makedirs(os.path.dirname(LEANPATH_FILE) or PAPERLIB_HOME, exist_ok=True)
    open(LEANPATH_FILE, "w").write(r.stdout.strip() + "\n")
    print("wrote", LEANPATH_FILE, "(%d path entries)" % (r.stdout.count(":") + 1))

if __name__ == "__main__":
    main()
