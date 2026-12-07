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
| `VERDICT_DATA` | `$PAPERLIB_HOME/verdict-data` | `declidx.sqlite`, `pldoc.sqlite`, headline embeddings. |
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

### 5. Known limits

- **The test set is self-chosen** (26 claims I wrote, with expected verdicts). After a first run and a rerun of three failures, 25/26 were correct and 26/26 acceptable (see Results). That is not an independent eval.
- **False claims are the weak point.** Direct negations (there are infinitely many primes; no positive solutions of x⁴+y⁴=z⁴) can work. Counterexamples that need an extra instantiation step (e.g. “every finite graph is 4-colourable”, via K₅) are usually reported as UNKNOWN. In an early run the tool also marked “the harmonic series converges” as PROVED, because the query rewrite quietly corrected the claim; that is fixed in the current judge prompt, but it is the kind of mistake to watch for.
- **UNKNOWN = not found here.** Coverage is PaperLib @73c76b4, Mathlib v4.36.0, and whatever else you index. The formal-papers-2025/2026 *paper* repos are not indexed. A paper that is not in PaperLib tells you nothing.
- **Other repos’ axioms are not kernel-checked.** Only PaperLib, Mathlib and Batteries are compiled here. A hit in FLT or carleson is reported CONDITIONAL with a note, even if its own proof has no `sorry`.
- **The Lean statement can still be wrong.** A clean axiom check means the *proof* is fine; it does not mean the formal statement is what the informal claim intended. PaperLib is AI-generated and its authors say to expect mistakes. Read the Lean statement.
- **Time:** typically **4–6 minutes per claim** (median 4.4 min in the test; range about 1.5–20 min), dominated by the thinking re-check of accepted matches. Search is 30–60 s once indexes are warm.
- **The judge is a 35B local model**, not a formal checker of “same meaning”. The axiom step is exact; the match is not. Custom definitions (e.g. `IsWagnerPlanar`) are judged from names and docstrings.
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

`verdict.py` (CLI) · `search.py` · `axioms.py` · `llm.py` · `config.py` · `testset.json` · `run_tests.py` · `summarize.py` · `recall.py` · `build_indexes.sh` · `build_docidx.py` · `build_declidx.py` · `emb_headlines.py` · `scripts/setup_paperlib.sh` · `scripts/build_mathlib_decls.py` · `scripts/build_premises.py` · `scripts/write_leanpath.py` · `scripts/lake-config.toml` · `env.example`.

Large indexes and caches are not in git (see `.gitignore`).
