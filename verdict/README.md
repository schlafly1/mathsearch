# Theorem verdict

Given an informal mathematical claim (plain English or LaTeX, optionally an arXiv id or paper title), decide whether it is formally established in Lean and return one of **PROVED**, **CONDITIONAL**, **FALSE**, or **UNKNOWN**, with evidence: Lean statement, repo, file:line, declaration name, GitHub link (pinned commit), kernel axiom list, match relation and confidence, collapsed near-duplicates, and the closest rejected candidates.

It searches [PaperLib](https://github.com/google-deepmind/formal-papers) (DeepMind formal-papers, commit `73c76b4`) together with Mathlib v4.36.0 and, if you build them, other indexed Lean repos. The judge model is local Ollama (`qwen3.6:35b` by default); embeddings use `nomic-embed-text`.

## Quick start

These steps assume a Linux or WSL machine, or a Spark/Jetson box. Ollama can run on this machine or on spark-2251 (which already has `qwen3.6:35b` and `nomic-embed-text`). **Always pass `num_ctx` 32768** in Ollama API calls: the default context is huge and will OOM-kill `ollama`. This tool already sets that option; do the same in any manual `curl` tests.

### 1. Prerequisites

| What | Notes |
|---|---|
| Python 3.10+ | 3.13 is fine. |
| `pip install -r verdict/requirements.txt` | Only `numpy` is required. |
| [elan](https://github.com/leanprover/elan) and Lean **v4.36.0** | `curl https://elan.lean-lang.org/elan-init.sh -sSf \| sh` then `elan default leanprover/lean4:v4.36.0` (or let Lake read formal-papers' `lean-toolchain`). |
| Disk | Plan on **30–40 GB** free for a comfortable install (see sizes below). About 20 GB can work if you use the lazy Lake cache and skip optional embeddings. Do not unpack the 6 GB PaperLib index onto a nearly full `/` or `/workspace`. |
| Ollama | `qwen3.6:35b` (judge, ~23 GB) and `nomic-embed-text` (~274 MB). On spark-2251 both are already installed; do not pull new models unless you mean to. Reach it with `OLLAMA_HOST` (see below). |
| `num_ctx` | **32768**, always. The new Ollama default is the model's max (262k) and has OOM-killed the server. |

Clone this repo and work from it:

```sh
git clone https://github.com/schlafly1/mathsearch.git
cd mathsearch/verdict
python3 -m pip install -r requirements.txt
cp env.example env.sh   # edit, then: source env.sh
```

### 2. Environment

`config.py` reads these (all optional). There are no machine IPs or `/workspace/...` paths in the code.

| Variable | Default | What |
|---|---|---|
| `OLLAMA_HOST` or `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama base URL. A host without a scheme gets `http://`. On the tailnet: `export OLLAMA_HOST=http://spark-2251:11434`. |
| `VERDICT_MODEL` | `qwen3.6:35b` | Judge model. |
| `PAPERLIB_HOME` | `~/paperlib` | Clone, sqlite index, Lake project, embeddings, `leanpath.txt`. |
| `PAPERLIB_PROJ` | `$PAPERLIB_HOME/fp` (or `proj/` if you created one) | Lake project used for `#print axioms`. |
| `PAPERLIB_DB` | `$PAPERLIB_HOME/data/paperlib.sqlite` | 4.75M-declaration index. |
| `LEANMATCH_ROOT` | parent of `verdict/` if `autoagent/` is there | This checkout. |
| `DECLS_SQLITE` | `$LEANMATCH_ROOT/reuse/data/decls.sqlite` if present, else `verdict/data/decls.sqlite` | Mathlib / other-repo declarations. |
| `PREMISES_SQLITE` | similar, else `verdict/data/premises.sqlite` | FTS over those declarations. |
| `VERDICT_DATA` | `$PAPERLIB_HOME/verdict-data` | `declidx.sqlite`, `pldoc.sqlite`, `paperidx.sqlite`, headline embeddings. |
| `PAPERS_HOME` | `$PAPERLIB_HOME/papers` | Sparse blob-less clones of formal-papers-2024/2025/2026 (for `--paper`). |
| `PAPDECL_SQLITE` | `$VERDICT_DATA/papdecl.sqlite` | Theorems of the paper repos (for `--lookup` and the verdict search; `./build_indexes.sh --papers`). |
| `PAPER_EMB` | `$VERDICT_DATA/pemb` | Embeddings of paper-theorem headlines. |
| `PAPER_YEARS` | `2024,2025,2026` | Which paper repos `build_paperidx.py` indexes. |
| `REPOS_META` | `verdict/data/repos_meta.tsv` | Repo name, GitHub URL, SHA (for links). |

Check that Python can see the layout:

```sh
python3 -c "import config; print(config.OLL, config.PAPERLIB_HOME)"
python3 verdict.py --help
```

### 3. Build the indexes (from scratch, in order)

Run these from `mathsearch/verdict` after `source env.sh`. The wrapper does the same sequence:

```sh
./scripts/setup_paperlib.sh          # step A
./build_indexes.sh                   # steps B–D (no embeddings)
./build_indexes.sh --embeddings      # also steps E (hours, needs Ollama)
# or all at once:
./build_indexes.sh --setup --embeddings
```

Individual commands, with time and size estimates from the original build (times vary a lot with disk and GPU load):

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
python3 ../autoagent/paperlib/pl_extract.py    # $PAPERLIB_HOME/data/paperlib.sqlite
python3 ../autoagent/paperlib/pl_moddoc.py     # adds table moddoc
python3 build_docidx.py                        # $VERDICT_DATA/pldoc.sqlite
```

`pl_extract.py` and `pl_moddoc.py` ship in `autoagent/paperlib/`. They read `PAPERLIB_HOME` (export it; those scripts still default to `/srv/paperlib` if it is unset). `build_indexes.sh` exports the verdict `config.py` values before calling them.

**C. Mathlib (and optional other-repo) index** — Mathlib-only extract ~10–20 min, decls ~0.3–1 GB, FTS ~100 MB, declidx ~100 MB.

```sh
python3 scripts/build_mathlib_decls.py \
  --mathlib $PAPERLIB_PROJ/.lake/packages/mathlib/Mathlib \
  --batteries $PAPERLIB_PROJ/.lake/packages/batteries/Batteries
# optional extra repos: --repo FLT=/path/to/FLT
python3 scripts/build_premises.py     # FTS from decls.sqlite
python3 build_declidx.py              # $VERDICT_DATA/declidx.sqlite
```

The 30-repo corpus used in the published test (FLT, carleson, formal-conjectures, …) is **not** in this git repo. Mathlib alone is enough to try the tool. To add other repos later, clone them at the SHAs in `data/repos_meta.tsv` (or use `autoagent/clone.sh`) and pass `--repo NAME=PATH`.

**C2. Paper catalog for `--paper`** (`build_paperidx.py`, also step 6b of `build_indexes.sh`) — about 1 min, about 40 MB download (about 150 MB on disk), needs only `git` and github.com access plus the PaperLib index from step B (no Lean, no Ollama):

```sh
python3 build_paperidx.py             # $VERDICT_DATA/paperidx.sqlite and $PAPERS_HOME/fp-2024..2026
```

If you already built the other indexes before this step existed, run just this command.

**C3. Theorems of the paper repos (optional; makes them searchable by `--lookup` and the verdict search)** (`build_paperdecls.py`, `emb_papers.py`, or `./build_indexes.sh --papers [--embeddings]`)

```sh
python3 build_paperdecls.py --fetch   # downloads the Lean sources, then indexes every theorem (needs paperidx.sqlite from C2)
python3 emb_papers.py                 # optional: nomic embeddings of ~212k headline theorems (resumable; run only 1-2 at once)
```

Size and time (measured): download about **1.3 GB** (git packs of the three repos, blob-filtered and sparse: only `Papers/**/*.lean`, `formalization.yaml` and `README.md` are fetched); about **7.4 GB** on disk under `$PAPERS_HOME` (working trees plus `.git`); the index `papdecl.sqlite` is about **5.1 GB** (3.5 million theorems and lemmas from 13,281 papers, with a full-text index) and takes about 10 minutes to build on 5 cores; the embeddings are about 0.3 GB and take about 2-3 hours against spark-2251 (about 25 texts per second, shared with other jobs). Budget **15 GB** of free disk for the whole step. Without the embeddings, paper theorems are still found by keyword (BM25); with them, also by meaning. Each paper theorem gets a `headline` flag for embedding: its documented theorems and top-ranked ones, at most 16 per paper (`PAPER_HL_CAP`).

For every theorem the index stores name, statement, docstring, file and line, whether its proof contains `sorry`, and the PaperLib megatheorems it textually depends on (the same approximation as `--paper`).

**D. Lean path for axiom checks** — already done by `setup_paperlib.sh`. To refresh:

```sh
python3 scripts/write_leanpath.py
```

**E. Embeddings (optional but recommended; needs `OLLAMA_HOST` and `nomic-embed-text`)** — PaperLib megatheorems a few minutes; module docs, Mathlib decls, and headline theorems ~1–3 h each.

```sh
python3 ../autoagent/paperlib/pl_emb.py mega   # $PAPERLIB_HOME/emb/vec_*.npy  (4,601 docs)
python3 ../autoagent/paperlib/pl_emb.py mod    # $PAPERLIB_HOME/emb/mod_*.npy  (85,800 module docs)
python3 ../autoagent/emb_build.py              # $LEANMATCH_ROOT/autoagent/emb/  (~292k decls if you have them)
python3 emb_headlines.py                       # $VERDICT_DATA/emb/h_*.npy  (resumable; ~276k docs)
```

Keyword (BM25) search works without embeddings; semantic / hybrid search needs them. Headline embeddings can be partial: the searcher reloads new chunks as they appear.

### 4. Usage

```sh
python3 verdict.py "Every 4-connected planar graph has a Hamiltonian cycle."
python3 verdict.py "If F is a family of k-element subsets of an n-element set, n >= 2k, and any two members of F intersect, then |F| <= binom(n-1, k-1)." \
  --json out.json --md out.md
python3 verdict.py "..." --arxiv 2501.01234 --title "..."     # optional hints
python3 run_tests.py                  # the 26-claim test set (resumable; use nohup)
python3 run_tests.py --out=runs3 F1 F2 F4
python3 summarize.py runs runs3       # later dirs override earlier ones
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

### 4b. Fast lookup (no LLM judge, seconds)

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

### 4c. arXiv paper search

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

### 4d. Recall check for the paper repos (`eval_recall.py`)

`python3 eval_recall.py [--no-emb]` runs `--lookup` (top 10) on the claims in `eval_claims.json`: 8 claims whose answer lives in a formal-papers-2024/25/26 paper (E1–E8, picked from those papers' own theorem docstrings) plus the 26 test-set claims. For each claim it records the best rank of a hit whose name matches an expected declaration name, with the paper index off ("before") and on ("after"). Claims with no expected name (U and T classes) are skipped, so 27 claims are scored. Output: `eval_recall_result.json`.

| | keyword only (`--no-emb`) | with embeddings |
|---|---|---|
| found in top 10, paper index off | 9 / 27 | 10 / 27 |
| found in top 10, paper index on | 18 / 27 | 17 / 27 |
| the 8 paper claims (E1–E8) | 0 → 8 | 0 → 8 |
| ranks after, E1–E8 (keyword only) | 8, 5, 6, 7, 4, 8, 5, 5 | |
| ranks after, E1–E8 (with embeddings) | | 7, 3, 3, 6, 1, 6, 4, 1 |

With embeddings the paper theorem is the top result for two of the eight (E5: tower bound for semialgebraic hypergraphs, arXiv:2602.18316; E8: column-stochastic aggregated matrix, arXiv:2412.13564). For the 26 test-set claims, which are almost all PaperLib/Mathlib results, the gain is smaller. The one loss is P5 (Brooks' theorem) with embeddings: the expected PaperLib name `chromaticNumber_eq_maxDegree_add_one_iff` was at rank 7 before and was pushed out of the top 10 by two paper theorems. One of them is Brooks' theorem itself (`Papers.arxiv_2411_14889.thm_brooks_colorable`, rank 7), and the top result both before and after is the PaperLib statement of Brooks' theorem `SimpleGraph.colorable_maxDegree_of_connected_of_not_complete_of_not_oddCycle`. The name-based scoring does not count this as found.

### 4e. Formalize: translate the claim into Lean (`--formalize`)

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

### 5. Known limits

- **The test set is self-chosen** (26 claims I wrote, with expected verdicts). After a first run and a rerun of three failures, 25/26 were correct and 26/26 acceptable (see Results). That is not an independent eval.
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

## Results (qwen3.6:35b judge, one run per claim)

Full tables: `results.md` / `results.csv` (combined), `results_runs.md` (first full pass). Per-claim JSON and markdown: `runs/` and `runs3/`. Test claims: `testset.json`.

**Run 2** (first full pass, 26 claims): 23/26 correct, 24/26 acceptable. Median 261 s, mean 353 s.

**Run 3** reran the three misses after prompt and ranking fixes (faithful restatement, claim wins over the rewrite, confirm step sees only the claim, kernel-checkable candidates first, teaching repos dropped). Combined: **25/26 correct, 26/26 acceptable.** The fixes were not re-run on the other 23 claims.

| class | n | run 2 correct | after reruns |
|---|---|---|---|
| PaperLib proves outright | 6 | 6 | 6 |
| Conditional on megatheorems | 5 | 5 | 5 |
| Mathlib classics | 4 | 4 | 4 |
| False claims | 4 | 1 | 3 (4 if F4's UNKNOWN is accepted) |
| Real but not formalized | 4 | 4 | 4 |
| Traps (dropped hypothesis) | 3 | 3 | 3 |
| **all** | 26 | **23** | **25** |

Misses of note: F2 (“the harmonic series converges”) was wrongly PROVED in run 2 and correctly FALSE after the fix. F1 (“only finitely many primes”) became FALSE but via a weaker lemma than Mathlib’s `Nat.exists_infinite_primes`. F4 (“every finite graph is 4-colourable”) stayed UNKNOWN both times; the four colour theorem matches were correctly rejected as weaker.

## Pipeline

1. **Expansion** (qwen): faithful restatement, usual name(s), search queries including a Lean-vocabulary query and a docstring-style query, guessed Lean names, and a negation of the claim.
2. **Retrieval** (`search.py`): reciprocal-rank fusion over PaperLib BM25, PaperLib docstring BM25 (bold `**Name**` headlines weighted 4x), nomic embeddings (megatheorems, module docs, headline theorems, Mathlib decls), and exact-name lookup. Near-duplicate statements are collapsed (Mathlib copy preferred, then an axiom-free PaperLib copy).
3. **Judge** (qwen, batches of 7): exact / stronger / weaker / negation / different, with confidence and a one-line reason. Extra Lean hypotheses make a statement weaker, never exact.
4. **Confirm** (qwen with thinking, one at a time, sees only the claim): up to 6 accepted candidates; stops at the first high-confidence standard-axiom match.
5. **Axioms** (`axioms.py`): `#print axioms` in the PaperLib Lake project, cached in `cache/axioms.json`.
6. **Decision** as in §4 above.

## Files

`verdict.py` (CLI) · `lookup.py` (fast lookup) · `paper.py` · `megadeps.py` · `build_paperidx.py` · `build_paperdecls.py` · `emb_papers.py` · `build_papers.sh` · `eval_recall.py` · `eval_claims.json` · `search.py` · `axioms.py` · `llm.py` · `config.py` · `testset.json` · `run_tests.py` · `summarize.py` · `recall.py` · `build_indexes.sh` · `build_docidx.py` · `build_declidx.py` · `emb_headlines.py` · `scripts/setup_paperlib.sh` · `scripts/build_mathlib_decls.py` · `scripts/build_premises.py` · `scripts/write_leanpath.py` · `scripts/lake-config.toml` · `env.example`.

Large indexes and caches are not in git (see `.gitignore`).
