#!/usr/bin/env python3
"""Download the prebuilt verdict indexes from Hugging Face and put them where config.py expects them.

  ./build_indexes.sh --download-indexes                 # all parts: core, emb, papers
  python3 scripts/download_indexes.py --parts core,emb  # skip the paper-repo theorems
  python3 scripts/download_indexes.py --force           # replace index files that already exist

Dataset: https://huggingface.co/datasets/schlafly/verdict-indexes (public).
Each part is a tar archive compressed with zstd. Inside, paperlib_home/... goes into $PAPERLIB_HOME and
verdict_data/... goes into $VERDICT_DATA; per-file overrides (PAPERLIB_DB, DECLS_SQLITE, MATHLIB_EMB, ...) are honored.
Downloads are resumable (curl -C - / hf download). Archives are cached in $VERDICT_DOWNLOAD_DIR
(default $VERDICT_DATA/downloads) and deleted after a successful unpack unless --keep-archives is given.
Needs the `zstd` program (apt install zstd / brew install zstd).
"""
import argparse, hashlib, os, shutil, subprocess, sys, tarfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import config as C  # noqa: E402

REPO = os.environ.get("VERDICT_INDEXES_REPO", "schlafly/verdict-indexes")
BASE_URL = os.environ.get("VERDICT_INDEXES_URL", f"https://huggingface.co/datasets/{REPO}/resolve/main")

# sha256 and sizes of the archives (same as MANIFEST.txt in the dataset)
PARTS = {
    "core":   ("verdict-indexes-core.tar.zst",   "f03a8d21b22388bab29a222c8349def08518d4ec97ce83a4fdafc4440df8659b", 1615822867, 8712282112),
    "emb":    ("verdict-indexes-emb.tar.zst",    "b2531838e367486e767e6bb475ad161e42a005aba4c6eaaf5c596fd4ff1ef0b6",  929463414, 1017025451),
    "papers": ("verdict-indexes-papers.tar.zst", "16b7a4cf7200966ecadf0fee2506e0607b1b08512436a291bb92123ecb6a071f", 1068596770, 5747243981),
}

# archive prefix -> (destination root, [(path inside the prefix, destination override or None)])
# Items are moved as a whole (a file or a directory).
LAYOUT = {
    "paperlib_home": [
        ("data/paperlib.sqlite", lambda: C.PLDB),
        ("emb", lambda: C.PLEMB),
    ],
    "verdict_data": [
        ("declidx.sqlite", lambda: C.IDX),
        ("pldoc.sqlite", lambda: C.DOCIDX),
        ("paperidx.sqlite", lambda: C.PAPERIDX),
        ("papdecl.sqlite", lambda: C.PAPDECL),
        ("decls.sqlite", lambda: C.DECLS),
        ("premises.sqlite", lambda: C.FTS),
        ("emb", lambda: C.HEMB),
        ("pemb", lambda: C.PAPEMB),
        ("memb", lambda: C.MEMB),
    ],
}


def log(*a):
    print(*a, flush=True)


def gb(n):
    return f"{n / 1e9:.2f} GB"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def have(cmd):
    return shutil.which(cmd) is not None


def download(fname, dest_dir, size):
    """Download BASE_URL/fname into dest_dir (resumable). Returns the local path."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, fname)
    if os.path.exists(path) and os.path.getsize(path) == size:
        return path
    url = f"{BASE_URL}/{fname}"
    log(f"downloading {url}")
    if have("curl"):
        subprocess.run(["curl", "-L", "--fail", "--retry", "5", "--retry-delay", "5", "-C", "-",
                        "--progress-bar", "-o", path, url], check=True)
    elif have("hf"):
        subprocess.run(["hf", "download", REPO, fname, "--repo-type", "dataset", "--local-dir", dest_dir], check=True)
    else:
        try:
            from huggingface_hub import hf_hub_download
        except ImportError:
            sys.exit("need curl, the `hf` command, or the huggingface_hub Python package to download")
        p = hf_hub_download(REPO, fname, repo_type="dataset", local_dir=dest_dir)
        if os.path.abspath(p) != os.path.abspath(path):
            shutil.move(p, path)
    return path


def zstd_tar_extract(archive, dest):
    """Extract a .tar.zst archive into dest."""
    os.makedirs(dest, exist_ok=True)
    if have("zstd"):
        z = subprocess.Popen(["zstd", "-dc", "-T0", archive], stdout=subprocess.PIPE)
        t = subprocess.run(["tar", "-xf", "-", "-C", dest], stdin=z.stdout)
        z.stdout.close()
        if z.wait() != 0 or t.returncode != 0:
            sys.exit(f"extracting {archive} failed")
        return
    try:
        with tarfile.open(archive, "r:zst") as tf:   # Python 3.14+
            tf.extractall(dest, filter="data")
    except Exception:
        sys.exit("zstd not found: install it (apt install zstd / brew install zstd) and rerun")


def nonempty(p):
    return os.path.isfile(p) or (os.path.isdir(p) and bool(os.listdir(p)))


def place(stage, force):
    """Move extracted items from stage/{paperlib_home,verdict_data} to the paths config.py resolves."""
    placed, skipped = [], []
    for prefix, items in LAYOUT.items():
        for rel, dest_fn in items:
            src = os.path.join(stage, prefix, rel)
            if not os.path.exists(src):
                continue
            dst = os.path.abspath(dest_fn().rstrip(os.sep))
            if nonempty(dst):
                if not force:
                    skipped.append(dst)
                    continue
                if os.path.isdir(dst) and not os.path.islink(dst):
                    shutil.rmtree(dst)
                else:
                    os.remove(dst)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isdir(dst) and not os.path.islink(dst):   # empty directory left over
                os.rmdir(dst)
            shutil.move(src, dst)
            placed.append(dst)
    return placed, skipped


def free_bytes(path):
    while not os.path.exists(path):
        path = os.path.dirname(path)
    return shutil.disk_usage(path).free


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parts", default="core,emb,papers", help="comma-separated subset of: core, emb, papers (default all)")
    ap.add_argument("--force", action="store_true", help="replace index files that already exist")
    ap.add_argument("--keep-archives", action="store_true", help="keep the downloaded .tar.zst files")
    ap.add_argument("--download-dir", default=os.environ.get("VERDICT_DOWNLOAD_DIR"),
                    help="where to cache downloads (default $VERDICT_DATA/downloads)")
    a = ap.parse_args()
    parts = [p.strip() for p in a.parts.split(",") if p.strip()]
    bad = [p for p in parts if p not in PARTS]
    if bad:
        sys.exit(f"unknown part(s): {', '.join(bad)} (choose from core, emb, papers)")

    dl_dir = os.path.abspath(a.download_dir or os.path.join(C.VERDICT_DATA, "downloads"))
    log(f"dataset:      https://huggingface.co/datasets/{REPO}")
    log(f"PAPERLIB_HOME {os.path.abspath(C.PAPERLIB_HOME)}")
    log(f"VERDICT_DATA  {os.path.abspath(C.VERDICT_DATA)}")
    log(f"download dir: {dl_dir}")

    need_dl = sum(PARTS[p][2] for p in parts if not os.path.exists(os.path.join(dl_dir, PARTS[p][0])))
    need_unpack = sum(PARTS[p][3] for p in parts)
    free = free_bytes(dl_dir if os.path.exists(os.path.dirname(dl_dir)) else C.VERDICT_DATA)
    if free < need_dl + need_unpack:
        log(f"warning: {gb(free)} free where the indexes go; about {gb(need_dl + need_unpack)} needed "
            f"({gb(need_dl)} download + {gb(need_unpack)} unpacked). Continuing anyway.")

    all_skipped = []
    for p in parts:
        fname, want_sha, size, _ = PARTS[p]
        log(f"\n=== part {p}: {fname} ({gb(size)}) ===")
        path = download(fname, dl_dir, size)
        got = sha256(path)
        if got != want_sha:
            sys.exit(f"sha256 mismatch for {fname}:\n  expected {want_sha}\n  got      {got}\n"
                     f"Delete {path} and rerun.")
        log(f"sha256 OK {got}")
        stage = os.path.join(dl_dir, f"unpack-{p}")
        shutil.rmtree(stage, ignore_errors=True)
        log("unpacking ...")
        zstd_tar_extract(path, stage)
        placed, skipped = place(stage, a.force)
        for d in placed:
            log(f"  placed   {d}")
        for d in skipped:
            log(f"  skipped  {d} (already exists; use --force to replace)")
        all_skipped += skipped
        shutil.rmtree(stage, ignore_errors=True)
        if not a.keep_archives:
            os.remove(path)
    try:
        if not os.listdir(dl_dir):
            os.rmdir(dl_dir)
    except OSError:
        pass

    log("\nIndexes as seen by config.py:")
    for name, path, req in C.missing_indexes():
        log(f"  {'OK     ' if os.path.exists(path) else 'missing'}  {name}: {path}")
    if all_skipped:
        log("\nSome files were kept as they were (see 'skipped' above).")
    log("\nNote: --paper lists a paper's Lean sources from the sparse paper-repo clones in $PAPERS_HOME; "
        "create them with: python3 build_paperidx.py")


if __name__ == "__main__":
    main()
