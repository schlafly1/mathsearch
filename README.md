# verdict — is this theorem proved in Lean?

**verdict** takes an informal mathematical claim (plain English or LaTeX) and checks whether it is formally established in Lean. It returns one of:

- **PROVED** — a matching Lean declaration exists and `#print axioms` shows only the three standard axioms (`propext`, `Classical.choice`, `Quot.sound`).
- **CONDITIONAL** — a match exists, but it depends on an unproved PaperLib *megatheorem* (the axiom `megatheoremAx`) or another non-standard axiom.
- **FALSE** — a matching negation or counterexample is proved with standard axioms.
- **UNKNOWN** — no faithful match was found. This means "not found in these indexes", not "unproved in mathematics".

Each answer comes with evidence: the Lean statement, the source repo, file and line, the declaration name, a GitHub link pinned to a commit, the kernel axiom list, how the statement relates to the claim (exact / stronger / weaker / negation) with a confidence, and the closest rejected candidates.

It searches [PaperLib](https://github.com/google-deepmind/formal-papers) (Google DeepMind's formal-papers, pinned at commit `73c76b4`; 4.75M declarations, 629 of them `@[megatheorem]`), Mathlib v4.36.0, and, optionally, the theorems of the paper repositories [formal-papers-2024](https://github.com/google-deepmind/formal-papers-2024), [-2025](https://github.com/google-deepmind/formal-papers-2025) and [-2026](https://github.com/google-deepmind/formal-papers-2026) (about 13,000 papers, 3.5M theorems). An LLM served by [Ollama](https://ollama.com) (default `qwen3.6:35b`) expands the query and judges matches; `nomic-embed-text` provides semantic search.

Four modes:

| Mode | What it does | Needs |
|---|---|---|
| `verdict.py "claim"` | full verdict with LLM judge and axiom check | Ollama judge model, Lean |
| `verdict.py --lookup "claim"` | ranked matches in seconds, no LLM judge | nothing beyond the indexes (`--no-emb` also skips embeddings) |
| `verdict.py --paper <arXiv id or title>` | has this paper been formalized, its main theorems, their megatheorem dependencies | paper catalog |
| `verdict.py --formalize "claim"` | also translate the claim into Lean and try to prove it or its negation | Lean, judge model, optional Goedel prover |

This is a prototype. Read [Known limits](#known-limits) and [Evaluation](#evaluation) before relying on it. Feedback is welcome on the [Lean Zulip thread](https://leanprover.zulipchat.com/#narrow/channel/219941-Machine-Learning-for-Theorem-Proving/topic/verdict.3A.20is.20this.20theorem.20already.20proved.20in.20Lean.3F/with/648322093) or in [GitHub issues](https://github.com/schlafly1/mathsearch/issues).


## Requirements

| What | Notes |
|---|---|
| OS | Linux or WSL. |
| Python | 3.10 or later. Only [numpy](https://numpy.org) is needed (`requirements.txt`). |
| Lean | [elan](https://github.com/leanprover/elan) with Lean **v4.36.0**: `curl https://elan.lean-lang.org/elan-init.sh -sSf \| sh -s -- -y --default-toolchain none`, then `source ~/.elan/env && elan default leanprover/lean4:v4.36.0`. Needed for axiom checks and `--formalize`. |
| git, curl, zstd | To fetch formal-papers, the paper repos and the prebuilt indexes. `zstd` is only needed for the prebuilt-index download (`sudo apt install zstd`, `brew install zstd`). |
| **Indexes** | **verdict needs search indexes (about 15 GB); they are not in this repository.** Either download the prebuilt ones from Hugging Face (3.6 GB download, 15.5 GB unpacked, a few minutes), or rebuild them yourself from the source libraries (hours; needs Ollama for embeddings). See [Quick start](#quick-start). |
| Ollama on a GPU machine | A judge/translator model of about 35B parameters (default `qwen3.6:35b`, about 23 GB) and `nomic-embed-text` (about 274 MB). Optional: `hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M` for the `--formalize` prover step. Smaller judge models will run but were not evaluated. Use 1–2 concurrent request streams; more can stall a shared server. |
| Disk | Prebuilt route: about **16 GB** for the PaperLib clone and Lake project (`--setup`, 15.6 GB measured) plus about 3 GB for elan and the Lean toolchain plus **15.5 GB** of unpacked indexes (and 3.6 GB of archives while downloading): plan on **40 GB free**. Rebuild route: about 15–20 GB for the clone, Lake project and core indexes, and about 15 GB more for the paper repos (step C3): 40–50 GB. |

Pull the models on the machine that runs Ollama (needed for the LLM modes and for embeddings; `--lookup --no-emb` needs neither):

```sh
ollama pull qwen3.6:35b          # judge / translator, about 23 GB
ollama pull nomic-embed-text     # embeddings, about 274 MB
ollama pull hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M   # optional, only for --formalize
```

**`num_ctx`:** every Ollama call from this tool sets `num_ctx` 32768. Newer Ollama versions otherwise default to the model's maximum context (262k), which can exhaust GPU memory and kill the server. Do the same in manual `curl` tests.


## Quick start

**verdict needs indexes** (about 15 GB of SQLite files and embeddings) that are **not part of this repository**. There are two ways to get them:

- **(a) Download the prebuilt indexes from Hugging Face** ([schlafly/verdict-indexes](https://huggingface.co/datasets/schlafly/verdict-indexes)): `./build_indexes.sh --download-indexes`. 3.6 GB download, 15.5 GB unpacked, a few minutes. This is the recommended route.
- **(b) Rebuild them from downloads of the source libraries**: [PaperLib / formal-papers](https://github.com/google-deepmind/formal-papers), Mathlib (pulled in by PaperLib's Lake project), and optionally the paper repos formal-papers-2024, -2025 and -2026. Run `./build_indexes.sh` with `--papers` and `--embeddings` as needed. It takes several hours and needs Ollama with `nomic-embed-text` for the embeddings (see [Building the indexes](#building-the-indexes)).

Either way, run `./build_indexes.sh --setup` as well: it clones formal-papers and sets up the Lake project that the `#print axioms` checks use. The index download does not include that.

First, install the prerequisites in [Requirements](#requirements) (Python 3.10+, git, curl, zstd, elan with Lean v4.36.0, and an Ollama server with the models if you want the LLM modes). Then:

```sh
git clone https://github.com/schlafly1/mathsearch.git
cd mathsearch
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp env.example env.sh        # edit OLLAMA_URL (default http://localhost:11434) and PAPERLIB_HOME (default ~/paperlib)
source env.sh
./build_indexes.sh --setup   # PaperLib clone + Lake project (needed for axiom checks); about 5 min, 16 GB. Stops after setup.
```

**(a) Fast path: download the prebuilt indexes** (a few minutes):

```sh
./build_indexes.sh --download-indexes   # from https://huggingface.co/datasets/schlafly/verdict-indexes
python3 build_paperidx.py               # ~20 s, recommended: sparse paper-repo clones, used by --paper to list a paper's Lean sources
```

`--download-indexes` needs the `zstd` program. It downloads the three parts
(`core`, `emb`, `papers`), checks their sha256, and unpacks them into `$PAPERLIB_HOME` and `$VERDICT_DATA`. Use
`--parts core,emb` to skip the paper-repo theorems, and `--force` to replace index files that already exist.
Existing files are otherwise kept. See [Prebuilt indexes](#prebuilt-indexes).

**(b) Or build the indexes yourself** from the source libraries (PaperLib clone and Lake project, all core indexes, the paper repos, and embeddings; several hours, needs Ollama):

```sh
./build_indexes.sh --setup --papers --embeddings
```

Or step by step: `./build_indexes.sh --setup` (clone + Lake, stops), then `./build_indexes.sh` (core indexes), then add `--papers` and/or `--embeddings`. Details, times and sizes are in [Building the indexes](#building-the-indexes).

Check what the tool sees:

```sh
python3 config.py          # resolved Ollama URL and index paths, with OK / missing
python3 verdict.py --help
```

Example queries:

```sh
python3 verdict.py --lookup --no-emb "Erdos-Ko-Rado theorem" -n 5
python3 verdict.py --lookup --no-emb --check-axioms --top-k 1 "Erdos-Ko-Rado theorem" -n 2   # runs Lean on the top hit
python3 verdict.py --paper 2407.14091                 # needs build_paperidx.py (above) to list the paper's Lean sources
python3 verdict.py "Lagrange's four-square theorem: every natural number is the sum of four squares."
```

Sample `--lookup` output (shortened):

```
$ python3 verdict.py --lookup --no-emb "Erdos-Ko-Rado theorem" -n 5
Lookup: Erdos-Ko-Rado theorem

 1. Finset.erdosKoRado_star_unique_univ   [PaperLib] theorem
    axioms: not checked
    ... : #ℱ = (Fintype.card X - 1).choose (k - 1) ↔ ∃ x : X, ℱ = starFamily x k
    doc: General ... **Erdős–Ko–Rado Star Uniqueness** theorem ...
    link: https://github.com/google-deepmind/formal-papers/blob/73c76b4.../PaperLib/.../UnequalCrossIntersecting.lean#L537

 2. Finset.ExtremalSetToolkit.erdos_ko_rado_card_le   [PaperLib] theorem
    ...
 4. Finset.erdos_ko_rado   [Mathlib] theorem
    ...
 5. Papers.arxiv_2407_14091.minDegreeEkrConjectureFor_zero   [paper arXiv:2407.14091] theorem
    paper: arXiv:2407.14091  On a $d$-degree Erd\H{o}s-Ko-Rado Theorem
    axioms: standard axioms (paper-level, from formalization.yaml)
    ...
```

## Configuration

All settings are environment variables read by `config.py`; all are optional.

| Variable | Default | What |
|---|---|---|
| `OLLAMA_URL` (or `OLLAMA_HOST`) | `http://localhost:11434` | Ollama base URL. A host without a scheme gets `http://`. |
| `VERDICT_MODEL` | `qwen3.6:35b` | Judge / translator model. |
| `EMBED_MODEL` | `nomic-embed-text` | Embedding model. |
| `GOEDEL_MODEL` | `hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M` | Prover for `--formalize`. |
| `PAPERLIB_HOME` | `~/paperlib` | formal-papers clone (`fp/`), `paperlib.sqlite`, PaperLib embeddings, Lake config, `leanpath.txt`. |
| `PAPERLIB_PROJ` | `$PAPERLIB_HOME/proj` if it exists, else `$PAPERLIB_HOME/fp` | Lake project used for `#print axioms`. |
| `PAPERLIB_DB` | `$PAPERLIB_HOME/data/paperlib.sqlite` | PaperLib declaration index. |
| `PAPERLIB_EMB` | `$PAPERLIB_HOME/emb` | PaperLib megatheorem and module-doc embeddings. |
| `VERDICT_DATA` | `$PAPERLIB_HOME/verdict-data` | Side indexes: `declidx.sqlite`, `pldoc.sqlite`, `paperidx.sqlite`, `papdecl.sqlite`, `decls.sqlite`, `premises.sqlite`, headline embeddings `emb/`, paper-theorem embeddings `pemb/`. |
| `DECLS_SQLITE` | `$VERDICT_DATA/decls.sqlite` | Mathlib (and optional other-repo) declarations. |
| `PREMISES_SQLITE` | `$VERDICT_DATA/premises.sqlite` | FTS5 over those declarations. |
| `MATHLIB_EMB` | `$VERDICT_DATA/memb` | Embeddings of those declarations (old name `AUTOAGENT_EMB` is still read). |
| `PAPERS_HOME` | `$PAPERLIB_HOME/papers` | Sparse, blob-less clones of formal-papers-2024/2025/2026. |
| `PAPERIDX_SQLITE` | `$VERDICT_DATA/paperidx.sqlite` | Paper catalog and megatheorem dependency edges (`--paper`). |
| `PAPDECL_SQLITE` | `$VERDICT_DATA/papdecl.sqlite` | Theorems of the paper repos. |
| `PAPER_EMB` | `$VERDICT_DATA/pemb` | Embeddings of paper-theorem headlines. |
| `PAPER_YEARS` | `2024,2025,2026` | Paper-repo years to index. |
| `REPOS_META` | `data/repos_meta.tsv` | Repo name, GitHub URL and commit, for links. |
| `VERDICT_EMB_F16` | unset | `1` keeps embedding matrices as float16 (less RAM, slower). |

Axiom checks are cached in `cache/axioms.json` in this checkout.


## Prebuilt indexes

The indexes are published as a public Hugging Face dataset:
[schlafly/verdict-indexes](https://huggingface.co/datasets/schlafly/verdict-indexes) (Apache-2.0).

| Part | Archive | Download | Unpacked | Contents |
|---|---|---:|---:|---|
| `core` | `verdict-indexes-core.tar.zst` | 1.62 GB | 8.71 GB | `paperlib.sqlite`, `pldoc.sqlite`, `decls.sqlite`, `premises.sqlite`, `declidx.sqlite`, `paperidx.sqlite` |
| `emb` | `verdict-indexes-emb.tar.zst` | 0.93 GB | 1.02 GB | PaperLib megatheorem/module-doc embeddings (`$PAPERLIB_HOME/emb`), headline embeddings (`emb/`), Mathlib/other-repo embeddings (`memb/`) |
| `papers` | `verdict-indexes-papers.tar.zst` | 1.07 GB | 5.75 GB | `papdecl.sqlite` (3.5M paper-repo theorems), paper-theorem embeddings (`pemb/`) |

```sh
./build_indexes.sh --download-indexes                    # all three parts
./build_indexes.sh --download-indexes --parts core,emb   # without the paper-repo theorems
python3 scripts/download_indexes.py --help               # same script, more options (--force, --keep-archives, --download-dir)
```

Each archive contains `paperlib_home/...` (placed in `$PAPERLIB_HOME`) and `verdict_data/...` (placed in `$VERDICT_DATA`);
overrides such as `PAPERLIB_DB`, `DECLS_SQLITE` or `MATHLIB_EMB` are honored. Downloads are cached in
`$VERDICT_DATA/downloads` (resumable) and removed after unpacking unless `--keep-archives` is given.
The DONE markers of the headline and paper-theorem embeddings are included.

Not in the dataset: the PaperLib clone and Lake project (`--setup`), the machine-specific `leanpath.txt`, and the sparse
paper-repo clones under `$PAPERS_HOME` (`python3 build_paperidx.py`, about 30–40 MB). Without those clones, `--paper`
still finds the paper and its metadata but reports `paper repo clone not found` instead of listing its Lean sources.

The dataset's `MANIFEST.txt` has the sha256 checksums and source commits: formal-papers `73c76b4`, Mathlib v4.36.0
`fc4f59e`, formal-papers-2024 `8c34f76`, -2025 `6ef2753`, -2026 `74af66e`.


## Building the indexes

`./build_indexes.sh [--setup] [--papers] [--embeddings]` runs the steps below in order. Times vary with disk and GPU load.

**A. PaperLib clone and Lake project** (`scripts/setup_paperlib.sh`) — 15–40 min, ~10–15 GB to start (grows with lazy oleans).

```sh
# clones https://github.com/google-deepmind/formal-papers at
# 73c76b4ba5589d4214cc55baeacc7d3984d29c86 into $PAPERLIB_HOME/fp,
# writes $PAPERLIB_HOME/lake-config.toml (public GCS + TauCeti caches) and env.sh,
# runs `lake update` then `lake exe cache get --mappings-only` (or `lake cache get --mappings-only`),
# and writes $PAPERLIB_HOME/leanpath.txt.
./scripts/setup_paperlib.sh
source $PAPERLIB_HOME/env.sh
```

`--mappings-only` stores only the cache index; each `#print axioms` on a new PaperLib module then fetches that module's olean (a few seconds, needs network). A full `lake exe cache get` is ~11.6 GB compressed and avoids later fetches. Mathlib / TauCeti / cslib are pinned at **v4.36.0** (Mathlib tag = commit `fc4f59e`).

**B. PaperLib declaration index** — extract ~30–90 min, sqlite 6.3 GB; module docs a few minutes; docstring FTS 10–30 min, 0.5 GB.

```sh
python3 scripts/pl_extract.py    # $PAPERLIB_HOME/data/paperlib.sqlite
python3 scripts/pl_moddoc.py     # adds table moddoc
python3 build_docidx.py          # $VERDICT_DATA/pldoc.sqlite
```

**C. Mathlib declaration index** — Mathlib-only extract ~10–20 min, decls ~0.3–1 GB, FTS ~100 MB, declidx ~100 MB.

```sh
python3 scripts/build_mathlib_decls.py \
  --mathlib $PAPERLIB_PROJ/.lake/packages/mathlib/Mathlib \
  --batteries $PAPERLIB_PROJ/.lake/packages/batteries/Batteries
# optional extra repos: --repo FLT=/path/to/FLT
python3 scripts/build_premises.py     # FTS from decls.sqlite
python3 build_declidx.py              # $VERDICT_DATA/declidx.sqlite
```

Mathlib alone is enough to try the tool. To add other Lean repos, clone them (the repo names, URLs and commits used in early tests are listed in `data/repos_meta.tsv`) and pass `--repo NAME=PATH`.

**C2. Paper catalog for `--paper`** (`build_paperidx.py`, also step 6b of `build_indexes.sh`) — about 1 min, about 40 MB download (about 150 MB on disk), needs only `git` and github.com access plus the PaperLib index from step B (no Lean, no Ollama):

```sh
python3 build_paperidx.py             # $VERDICT_DATA/paperidx.sqlite and $PAPERS_HOME/fp-2024..2026
```


**C3. Theorems of the paper repos (optional; makes them searchable by `--lookup` and the verdict search)** (`build_paperdecls.py`, `emb_papers.py`, or `./build_indexes.sh --papers [--embeddings]`)

```sh
python3 build_paperdecls.py --fetch   # downloads the Lean sources, then indexes every theorem (needs paperidx.sqlite from C2)
python3 emb_papers.py                 # optional: nomic embeddings of ~212k headline theorems (resumable; run only 1-2 at once)
```

Size and time (measured): download about **1.3 GB** (git packs of the three repos, blob-filtered and sparse: only `Papers/**/*.lean`, `formalization.yaml` and `README.md` are fetched); about **7.4 GB** on disk under `$PAPERS_HOME` (working trees plus `.git`); the index `papdecl.sqlite` is about **5.1 GB** (3.5 million theorems and lemmas from 13,281 papers, with a full-text index) and takes about 10 minutes to build on 5 cores; the embeddings are about 0.3 GB and take about 2-3 hours on a single GPU box (about 25 texts per second). Budget **15 GB** of free disk for the whole step. Without the embeddings, paper theorems are still found by keyword (BM25); with them, also by meaning. Each paper theorem gets a `headline` flag for embedding: its documented theorems and top-ranked ones, at most 16 per paper (`PAPER_HL_CAP`).

For every theorem the index stores name, statement, docstring, file and line, whether its proof contains `sorry`, and the PaperLib megatheorems it textually depends on (the same approximation as `--paper`).

**D. Lean path for axiom checks** — already done by `setup_paperlib.sh`. To refresh:

```sh
python3 scripts/write_leanpath.py
```

**E. Embeddings (optional but recommended; needs Ollama and the embedding model)** — PaperLib megatheorems a few minutes; module docs, Mathlib decls and headline theorems ~1–3 h each.

```sh
python3 scripts/pl_emb.py mega   # $PAPERLIB_HOME/emb/vec_*.npy  (4,601 docs)
python3 scripts/pl_emb.py mod    # $PAPERLIB_HOME/emb/mod_*.npy  (85,800 module docs)
python3 scripts/emb_mathlib.py   # $MATHLIB_EMB/                (Mathlib/other-repo decls)
python3 emb_headlines.py         # $VERDICT_DATA/emb/h_*.npy    (resumable; ~276k docs)
```

Keyword (BM25) search works without embeddings; semantic / hybrid search needs them. Headline embeddings can be partial: the searcher reloads new chunks as they appear.

## Usage

```sh
python3 verdict.py "Every 4-connected planar graph has a Hamiltonian cycle."
python3 verdict.py "If F is a family of k-element subsets of an n-element set, n >= 2k, and any two members of F intersect, then |F| <= binom(n-1, k-1)." \
  --json out.json --md out.md
python3 verdict.py "..." --arxiv 2501.01234 --title "..."     # optional hints
python3 run_tests.py                  # the 26-claim test set (resumable; use nohup); writes runs/judge/
python3 summarize.py runs/judge       # -> results/runs_judge.csv and .md
```

**What each verdict means**

- **PROVED** — a matching Lean declaration exists, compiles, and `#print axioms` shows only `propext`, `Classical.choice` and `Quot.sound`.
- **CONDITIONAL** — a match exists, but it depends on `megatheoremAx`, `sorryAx` or another non-standard axiom, *or* it was found only in a repo this tool does not build (axioms unverified). Megatheorems are listed by name.
- **FALSE** — a matching negation or counterexample is proved with standard axioms. The tool searches for this by expanding a negation of the claim.
- **UNKNOWN** — no faithful match was found (or the only hits are unproved `sorry` statements, e.g. in formal-conjectures). Closest candidates and why each was rejected are listed. **UNKNOWN means “not found in these indexes”, not “unproved in mathematics”.**

**Sample (shortened)** — four colour theorem:

```
## Verdict: **CONDITIONAL**
Claim: The four colour theorem: every finite planar graph can be properly vertex-coloured with four colours.
Why: matched by PaperLib.FourColor.IsWagnerPlanar.colorable_four, which depends on
     unproved megatheorem(s): PaperLib.FourColor.IsWagnerPlanar.colorable_four

### Evidence: `PaperLib.FourColor.IsWagnerPlanar.colorable_four`
- source: PaperLib  file: `PaperLib/Combinatorics/StructuralDecomposition/FourColor.lean:311`
- link: https://github.com/google-deepmind/formal-papers/blob/73c76b4…/PaperLib/…/FourColor.lean#L311
- match: **exact**, confidence high
- axioms (kernel (#print axioms)): megatheorem [propext, Classical.choice, Quot.sound,
  PaperLib.FourColor.IsWagnerPlanar.colorable_four.megatheoremAx]
```

A true Mathlib theorem looks the same except the verdict is **PROVED** and the axiom list is only the three standard ones (for example `Finset.erdos_ko_rado` in Mathlib, or Lagrange’s four-square theorem as `Nat.sum_four_squares`).

### Fast lookup (no LLM judge, seconds)

`--lookup` runs only the retrieval stage (FTS5 BM25 over PaperLib and Mathlib/other repos, plus nomic-embed-text embeddings when the embedding indexes exist and Ollama is reachable). It never calls the judge model, so it needs Ollama only for the one query embedding (`--no-emb` skips even that). You read the matches and judge them yourself.

```sh
python3 verdict.py --lookup "Every 4-connected planar graph has a Hamiltonian cycle."          # top 10
python3 verdict.py --lookup "..." -n 20 --json                    # JSON on stdout (or --json out.json)
python3 verdict.py --lookup "..." --check-axioms --top-k 3        # also run #print axioms on the top 3
python3 lookup.py "..."                                           # same thing, standalone
```

Each result shows the full name, source (`PaperLib`, `Mathlib`, another indexed repo, or `paper arXiv:<id>` for a theorem from a formal-papers-2024/2025/2026 paper, shown with the paper's title and a link at that repo's pinned commit), the Lean statement (long binder lists are elided and the conclusion is kept), the docstring headline, a GitHub link to file and line at the pinned commit, and the axiom status:

| Status | Meaning |
|---|---|
| `megatheorem` / `megatheorem corollary` | taken from the PaperLib index (no Lean run): an axiom-backed, unproved result, or something proved from one |
| `sorry` | the declaration is an unfinished `sorry` (read from the index) |
| `not checked` | nothing suspicious in the index, but `#print axioms` was not run; this is **not** a proof that it is axiom-clean |
| `standard axioms (paper-level, from formalization.yaml)` | paper-repo hit: the paper's `formalization.yaml` declares only the three standard axioms, so every theorem in it is axiom-clean. This is DeepMind's declaration, not re-checked by Lean here |
| `depends on megatheorem (...)` / `not verified (paper declares non-standard axioms ...)` | paper-repo hit in a paper that declares megatheorems: the theorem's own dependencies are listed when the source scan finds them; otherwise its status is not verified |
| `standard axioms only` / `non-standard axioms: ...` | from `--check-axioms` (kernel `#print axioms`, via `axioms.py`; the first check of a PaperLib module may take a minute while its oleans are fetched; results are cached in `cache/axioms.json`). Repos that are not built here show `not checked (...)` |

The ranking is the same reciprocal-rank fusion as the full tool. Hits that are `sorry` exercises are listed after the others, and at least n/4 of the results (minimum 1) come from each of PaperLib, the paper repos and Mathlib/other repos when each has candidates. Typical time is about 5–6 s per query with embeddings on a warm box and under 1 s with `--no-emb`; the first query after the OS cache has been evicted can take 10–20 s while the indexes are read from disk (the embedding matrices, about 1.8 GB as float32, are loaded on every run; set `VERDICT_EMB_F16=1` to keep them as float16 and use less RAM, slower).

### arXiv paper search

`--paper` answers "has this paper been formalized, what are its main theorems, and which unproved megatheorems do they rest on?" It looks in the paper repos [formal-papers-2024](https://github.com/google-deepmind/formal-papers-2024), `-2025` and `-2026` (about 13,000 papers, one Lean project per paper) and in PaperLib module docstrings that cite the arXiv id.

```sh
python3 verdict.py --paper 2407.14091                       # by arXiv id
python3 verdict.py --paper "d-degree Erdos-Ko-Rado theorem" # by title words
python3 verdict.py --paper 2407.20023 --max-theorems 12 --json
python3 paper.py 2407.20023                                 # same thing, standalone
```

What it prints: the paper's id, title, authors and a link to its directory; the **declared axioms** from the paper's `formalization.yaml` (`status.axioms`: this is the authoritative paper-wide summary, and it names every megatheorem the whole formalization depends on); notes from the README when the formalizers recorded discrepancies in the source paper; the main theorems (statement, link, and the megatheorems each one depends on, transitively through the paper's own lemmas and through PaperLib corollaries, each with its source link); and the PaperLib modules that cite the paper. If nothing is found it says so, and lists similar titles. A title that does not match the catalog well is mapped to an id with the public arXiv API (needs internet; `--online` forces this step).

How it works: `build_paperidx.py` (run as step 6b of `build_indexes.sh`, about a minute, about 40 MB download (about 150 MB on disk), no Lean) makes blob-less sparse git clones of the three paper repos under `$PAPERS_HOME` (default `$PAPERLIB_HOME/papers`) and reads each paper's `formalization.yaml` into `$VERDICT_DATA/paperidx.sqlite` (title, authors, declared axioms, sorry count). It also records, from the PaperLib sources, which megatheorems each corollary refers to. The Lean files of a single paper are fetched the first time you ask for it (`git sparse-checkout add`, a few MB, a few seconds). Needs `git` and internet access to github.com on first use of each paper.

To refresh the catalog later: `python3 build_paperidx.py --update`. To build only the new index: `python3 build_paperidx.py` (add `--skip-deps` to skip the PaperLib scan).

Main theorems are chosen heuristically: public theorems in `Main*` modules, docstrings that say "Main Theorem", names the README mentions in backticks, then the rest. Treat the list as a starting point.

### Formalize: translate the claim into Lean (`--formalize`)

`--formalize` writes the claim as 1–3 Lean 4 propositions (qwen, compile-and-fix loop, told never to "correct" the claim), back-translates
each to English and checks that it matches the claim, then tries to prove the statement or its negation: `exact?`, a type-shape search over
Mathlib/PaperLib statements by the statement's head constants, trying the top hits as closers, and a short Goedel-Prover-V2 attempt. Closed
proofs get `#print axioms`. Only proofs of candidates judged a faithful match count. A formal PROVED/FALSE overrides a judge UNKNOWN or
CONDITIONAL; a contradiction keeps the judge verdict with a CONFLICT warning. Details and results: `FORMALIZE.md`.

```sh
python3 verdict.py --formalize "Cayley–Hamilton: every square matrix over a commutative ring is annihilated by its own characteristic polynomial."
python3 verdict.py --formalize --prove-secs 0 "..."     # without the Goedel prover
python3 verdict.py --lookup --formalize "..."           # fast lookup + formal step, no judge
```

On the 26-claim test set it moved 23 → 24 correct (25 → 26 acceptable); the change is M3, UNKNOWN → PROVED. It adds a median 279 s per claim.
## Troubleshooting

**`error: to use `cache get` with a custom endpoint, the `--scope` or `--repo` option must be set`** (during `--setup`). Newer Lake versions need `--repo` for a custom cache endpoint. `scripts/setup_paperlib.sh` already passes it; if you see this error you are on an old checkout: `git pull`, then rerun `./build_indexes.sh --setup`. The step is safe to rerun.

**`PaperLib index not found at ...`, `paper index not found`, `paper repo clone not found`, or `missing` lines in `python3 config.py`.** The indexes are not in place. Run `python3 config.py` to see which are missing and where verdict looks, then:

| Missing | Run |
|---|---|
| `PaperLib sqlite`, `FTS`, `declaration table`, `docstring FTS`, `decl side-index`, `paper catalog` (core indexes) | `./build_indexes.sh --download-indexes` (prebuilt), or `./build_indexes.sh` (rebuild, hours) |
| `PaperLib embeddings`, `Mathlib/repo embeddings`, `headline embeddings` | `./build_indexes.sh --download-indexes --parts emb`, or rebuild with `./build_indexes.sh --embeddings` (needs Ollama) |
| `paper-repo theorems`, `paper-theorem embeddings` (optional) | `./build_indexes.sh --download-indexes --parts papers`, or `./build_indexes.sh --papers [--embeddings]` |
| `paper repo clone not found` (`--paper` lists no Lean sources) | `python3 build_paperidx.py` |
| `Lean path file` | `./build_indexes.sh --setup` (or `python3 scripts/write_leanpath.py` if the Lake project exists) |

If you set `PAPERLIB_HOME` or `VERDICT_DATA` differently when downloading than when running, the tool looks in the wrong place: `source env.sh` in every shell. `--download-indexes` also needs `zstd`.

**Ollama is unreachable** (`warning: Ollama is not reachable at ...`, or `error: the verdict judge needs an Ollama server`). Check `echo $OLLAMA_URL` and `curl -m 5 $OLLAMA_URL/api/tags`. If Ollama runs on another machine, start it with `OLLAMA_HOST=0.0.0.0` and use that machine's address (a firewall or Tailscale may be in the way). Without Ollama, `--lookup` falls back to keyword (BM25) search automatically, `--lookup --no-emb` never contacts it, and `--paper` does not need it; the full verdict and `--formalize` do need it. Make sure the models are pulled (see [Requirements](#requirements)): `curl $OLLAMA_URL/api/tags` should list `qwen3.6:35b` and `nomic-embed-text`.

**Out of GPU memory, a stalled or crashed Ollama server, or very slow answers.** Always set `num_ctx` (32768 or less): without it, current Ollama defaults to the model's full context (262k for qwen3.6), which can exhaust GPU memory and kill the server. This tool sets it on every call; do the same in manual `curl` tests, e.g. `"options": {"num_ctx": 32768}`. Use at most 1–2 concurrent requests (e.g. one `run_tests.py` at a time). If the 23 GB judge does not fit your GPU, set `VERDICT_MODEL` to a smaller model (quality was not evaluated). Embeddings alone need only `nomic-embed-text` (about 274 MB).

**The first `--check-axioms` on a new PaperLib module takes seconds or fails offline.** `--setup` fetches only the Lake cache index (`--mappings-only`); each module's compiled `.olean` is downloaded the first time it is checked. Needs network access to the Lake cache. A full `lake exe cache get` (about 11.6 GB) avoids that. If `lean` is not found, install elan and run `source ~/.elan/env`.

**Lean/elan warnings such as `$HOME differs from euid-obtained home directory`** are harmless when you run under a different `HOME` (for example in a container or test sandbox).


## Known limits

- **The test set is self-chosen** (26 claims written by the author, with expected verdicts). After a first run and a rerun of three failures, 25/26 were correct and 26/26 acceptable (see Results). That is not an independent eval.
- **False claims are the weak point.** Direct negations (there are infinitely many primes; no positive solutions of x⁴+y⁴=z⁴) can work. Counterexamples that need an extra instantiation step (e.g. “every finite graph is 4-colourable”, via K₅) are usually reported as UNKNOWN. In an early run the tool also marked “the harmonic series converges” as PROVED, because the query rewrite quietly corrected the claim; that is fixed in the current judge prompt, but it is the kind of mistake to watch for.
- **UNKNOWN = not found here.** Coverage is PaperLib @73c76b4, Mathlib v4.36.0, and whatever else you index. The formal-papers-2024/2025/2026 paper repos are searched by `--paper` and, if you ran the C3 step (`--papers`), their theorems are part of `--lookup` and the verdict search too (all 3.5M theorems by keyword, about 212k headline theorems also by meaning). Without that step they are not. A paper that is in none of these tells you nothing.
- **Other repos’ axioms are not kernel-checked.** Only PaperLib, Mathlib and Batteries are compiled here. A hit in FLT or carleson is reported CONDITIONAL with a note, even if its own proof has no `sorry`.
- **The Lean statement can still be wrong.** A clean axiom check means the *proof* is fine; it does not mean the formal statement is what the informal claim intended. PaperLib is AI-generated and its authors say to expect mistakes. Read the Lean statement.
- **Time:** typically **4–6 minutes per claim** (median 4.4 min in the test; range about 1.5–20 min), dominated by the thinking re-check of accepted matches. Search is 30–60 s once indexes are warm.
- **The judge is a 35B local model**, not a formal checker of “same meaning”. The axiom step is exact; the match is not. Custom definitions (e.g. `IsWagnerPlanar`) are judged from names and docstrings.
- **Paper-repo hits** are labelled `paper arXiv:<id>` and judged like any other candidate. A PROVED verdict from a paper hit rests on the paper's declared axioms (formalization.yaml), not on a Lean run here; per-theorem megatheorem dependencies in a paper that declares megatheorems come from a source scan and can miss some. Papers can restate PaperLib/Mathlib results under other names (duplicates are collapsed by statement text only when they are identical), and 28% of paper theorems have no docstring, so the keyword match leans on the name and statement.
- **Source quota:** lookup reserves at least n/4 of the top n (min 1) for each source class. When paper theorems enter, they can push a lower-ranked PaperLib/Mathlib hit out of the top n (seen for P5 with n = 10).
- **`--lookup`**: no judge, so a high rank only means similar wording or meaning; `not checked` is not a clean-axioms guarantee; the ranking favors PaperLib docstring matches.
- **`--paper`**: megatheorem dependencies per theorem come from matching identifiers in the source text, not from the kernel. In a check against `#print axioms` on 8 PaperLib corollaries it found 7 of the 9 megatheorem dependencies and reported none that were wrong; a few dependencies that go through instances, `open` namespaces or macros are missed. The paper-level `declared axioms` line (from the paper's `formalization.yaml`) is more reliable. Main-theorem selection is a heuristic. Papers' own axioms are not re-checked with Lean here. Titles are matched against the catalog first; the arXiv API is only a fallback.
- First axiom check of a new PaperLib module needs network (lazy cache). Section `variable`s are not shown to the judge.

## Evaluation

All test claims were chosen by the author, so these numbers are not an independent evaluation. Per-claim tables are in [`results/`](results/).

### Verdict accuracy (26 claims in `testset.json`, qwen3.6:35b judge)

| | correct | acceptable |
|---|---|---|
| first full pass (`results/verdict_run2.csv`) | 23 / 26 | 24 / 26 |
| combined with reruns of 3 misses after prompt and ranking fixes (`results/verdict_combined.csv`) | 25 / 26 | 26 / 26 |
| judge-only baseline rerun on current code (`results/judge_only_baseline.csv`) | 23 / 26 | 25 / 26 |
| same baseline + `--formalize` (`results/formalize_before_after.csv`) | 24 / 26 | 26 / 26 |

| class | n | first pass correct | after reruns |
|---|---|---|---|
| PaperLib proves outright | 6 | 6 | 6 |
| Conditional on megatheorems | 5 | 5 | 5 |
| Mathlib classics | 4 | 4 | 4 |
| False claims | 4 | 1 | 3 (4 if F4's UNKNOWN is accepted) |
| Real but not formalized | 4 | 4 | 4 |
| Traps (dropped hypothesis) | 3 | 3 | 3 |
| **all** | 26 | **23** | **25** |

Misses of note: F2 ("the harmonic series converges") was wrongly PROVED in the first pass and correctly FALSE after the fix. F1 ("only finitely many primes") became FALSE but via a weaker lemma than Mathlib's `Nat.exists_infinite_primes`. F4 ("every finite graph is 4-colourable") stayed UNKNOWN; the four colour theorem matches were correctly rejected as weaker.

`--formalize` changed one claim: M3 (Cayley–Hamilton), UNKNOWN → PROVED, because `exact?` closed the translated statement. The formal step adds a median 279 s per claim (judge only: median 176 s). The Goedel prover closed nothing in this evaluation. 18 of 26 claims got at least one Lean translation that compiled, and 42 of 45 compiled translations were judged faithful to the claim. The 8 claims with no compiling translation failed mostly because the translator used definition names that do not exist (for example `SimpleGraph.IsPlanar` instead of PaperLib's `IsWagnerPlanar`). See [FORMALIZE.md](FORMALIZE.md).

### Lookup recall (27 scored claims in `eval_claims.json`, top 10)

8 claims (E1–E8) have their answer in a formal-papers-2024/25/26 paper; the other 19 are test-set claims with an expected declaration.

| found in top 10 | keyword only (`--no-emb`) | with embeddings |
|---|---|---|
| paper index off | 9 / 27 | 10 / 27 |
| paper index on | 18 / 27 | 17 / 27 |
| the 8 paper claims (E1–E8), off → on | 0 → 8 | 0 → 8 |

With embeddings the paper theorem is the top result for two of the eight (E5: tower bound for semialgebraic hypergraphs, arXiv:2602.18316; E8: column-stochastic aggregated matrix, arXiv:2412.13564). The one loss with embeddings is P5 (Brooks' theorem): the expected PaperLib name dropped out of the top 10, pushed down by two paper theorems, one of which is Brooks' theorem itself. Per-claim ranks: `results/recall_with_embeddings.csv`.

## Pipeline

1. **Expansion** (qwen): faithful restatement, usual name(s), search queries including a Lean-vocabulary query and a docstring-style query, guessed Lean names, and a negation of the claim.
2. **Retrieval** (`search.py`): reciprocal-rank fusion over PaperLib BM25, PaperLib docstring BM25 (bold `**Name**` headlines weighted 4x), nomic embeddings (megatheorems, module docs, headline theorems, Mathlib decls), and exact-name lookup. Near-duplicate statements are collapsed (Mathlib copy preferred, then an axiom-free PaperLib copy).
3. **Judge** (qwen, batches of 7): exact / stronger / weaker / negation / different, with confidence and a one-line reason. Extra Lean hypotheses make a statement weaker, never exact.
4. **Confirm** (qwen with thinking, one at a time, sees only the claim): up to 6 accepted candidates; stops at the first high-confidence standard-axiom match.
5. **Axioms** (`axioms.py`): `#print axioms` in the PaperLib Lake project, cached in `cache/axioms.json`.
6. **Decision** as described under [What each verdict means](#usage).

## Files

| Path | What |
|---|---|
| `verdict.py` | CLI: full verdict, `--lookup`, `--paper`, `--formalize` |
| `lookup.py`, `paper.py`, `formalize.py` | fast lookup, arXiv paper search, claim-to-Lean step (also standalone) |
| `search.py`, `megadeps.py` | hybrid retrieval (BM25 + embeddings, reciprocal-rank fusion); megatheorem dependency scan |
| `axioms.py`, `llm.py`, `config.py` | `#print axioms` runner and cache; Ollama client (`num_ctx` 32768); paths and settings |
| `build_indexes.sh`, `build_papers.sh`, `scripts/setup_paperlib.sh`, `scripts/download_indexes.py` | index building, PaperLib/Lake setup, and downloading the prebuilt indexes (`--download-indexes`) |
| `scripts/pl_extract.py`, `scripts/pl_moddoc.py`, `scripts/pl_emb.py`, `scripts/emb_mathlib.py` | PaperLib index, module docs, embeddings |
| `build_docidx.py`, `build_declidx.py`, `build_paperidx.py`, `build_paperdecls.py`, `emb_headlines.py`, `emb_papers.py`, `scripts/build_mathlib_decls.py`, `scripts/build_premises.py`, `scripts/write_leanpath.py` | other index builders |
| `run_tests.py`, `summarize.py`, `fz_tests.py`, `fz_summarize.py`, `eval_recall.py`, `recall.py` | evaluation drivers |
| `testset.json`, `eval_claims.json` | the 26-claim test set and the 34-claim recall set |
| `results/` | compact result tables (CSV) |
| `FORMALIZE.md` | details of the `--formalize` step |
| `env.example` | example environment file |

Large indexes, caches and per-run outputs are not in git (see `.gitignore`).

## Feedback

Comments, questions and claims that verdict gets wrong are welcome in the [Lean Zulip thread "verdict: is this theorem already proved in Lean?"](https://leanprover.zulipchat.com/#narrow/channel/219941-Machine-Learning-for-Theorem-Proving/topic/verdict.3A.20is.20this.20theorem.20already.20proved.20in.20Lean.3F/with/648322093) (channel *Machine Learning for Theorem Proving*), or as [GitHub issues](https://github.com/schlafly1/mathsearch/issues).

## License and third-party data

This code is under the [MIT License](LICENSE).

PaperLib and the formal-papers-2024/2025/2026 repositories are **downloaded by the setup scripts, not bundled** in this repository. They are published by Google DeepMind under the Apache-2.0 license, and Mathlib is under Apache-2.0 as well. Their terms apply to the data you download.
