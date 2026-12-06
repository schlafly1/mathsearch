# PaperLib (Google DeepMind formal-papers) in the automated Lean agent

Date: 2026-12-05 (PT). Model for every run: qwen3.6:35b on spark-2251 (Ollama, num_ctx 32768). Budget per goal as in `../agent.py`: <=10 compiles, <=10 min wall-clock model time, <=24 turns.

Ollama is reached through `OLLAMA_HOST` (or `OLLAMA_URL`); default `http://127.0.0.1:11434`. PaperLib's large index, embeddings, and Lake project live under `PAPERLIB_HOME` (default `/srv/paperlib`) and are not in git. See `../config.py`.

## What was built (scripts and results in this folder; big data under `$PAPERLIB_HOME`, default `/srv/paperlib`)
| piece | file | notes |
|---|---|---|
| declaration index | `pl_extract.py` -> `$PAPERLIB_HOME/data/paperlib.sqlite` (6.3 GB) | PaperLib @ 73c76b4: 85,800 modules, 4,753,888 declarations (3.75 M public), **629 `megatheorem`**, **4,058 `megatheorem_corollary`**; name, kind, statement, docstring, module, file:line, attributes; FTS5 table `p`; import graph `imp`; module docstrings `moddoc` (`pl_moddoc.py`) |
| embeddings | `pl_emb.py` -> `$PAPERLIB_HOME/emb` | nomic-embed-text on Spark: all megatheorems+corollaries (4,601) done; module docstrings 85,800 docs: done after the P/Q runs ended (21 chunks). NOT used in the P/Q runs (`PL_NO_MODEMB=1`). |
| combined search | `plretrieval.py` | BM25 (+ embeddings when present) over PaperLib; `agent_pl.py` shows Mathlib + (other repos) + PaperLib results, each tagged `[PaperLib: MODULE]`, megatheorems flagged "UNPROVED", corollaries "depends on an axiom", "(in scope)" when the module is already imported |
| axiom-aware import | `agent_pl.py` (`PLTool.do_import`) | `<import>PaperLib NAME</import>` -> `lake build MODULE` lazily fetches the prebuilt olean from the public cache (4-7 s), `#print axioms NAME`, reports standard-only vs megatheorem axioms; `import MODULE` is added to the file. Every proof compile ends with `#print axioms GOAL`: standard axioms only = **solved**; only extra axioms are `*.megatheoremAx` = **solved with axioms**; any other extra axiom/sorry = failure. Refuses the goal itself and (for Q goals) every module that imports the goal's module. |
| Lean env | `$PAPERLIB_HOME/proj` (formal-papers lakefile + AutoPre/Papers libs), `$PAPERLIB_HOME/env.sh`, `lake-config.toml` | Mathlib v4.36.0 **is** our fc4f59e (identical). TauCeti d91980b, cslib 22b3963, cslib-frontier 3edaa3e. PaperLib/TauCeti oleans are fetched lazily from the public caches (`lake cache get --mappings-only`); full PaperLib cache would be ~11.6 GB compressed (under the 15 GB limit); 7.8 GB downloaded so far. |
| goals | `make_pl_goals.py`, `pl_prep.py`, `goals/`, `cache/` | P01-P16: short theorems from formal-papers-2025/2026 papers (arXiv 2512.* / 261x.*) whose original proof uses PaperLib lemmas (P07, P11 dropped: not splittable / paper module doesn't build). Q01-Q04: PaperLib `megatheorem_corollary` proofs whose key megatheorem lives in an imported module (they can only be solved with axioms). All 18 pass the oracle (original proof compiles; Q goals show the `megatheoremAx`). |
| agent | `agent_pl.py` | arms LR (Mathlib retrieval), LRP (+PaperLib search/import), LRXP (+other-repo import +PaperLib) |
| scripts | `run_pq.sh`, `summarize_pl.py`, `eval_search.py`, `find_cands.py` | |

## Results (`results.csv`, per-run; summary in `logs/summary.txt`)
### New PaperLib goals (qwen3.6:35b, 18 goals)
| arm | P (paper, 14) solved | Q (megatheorem corollaries, 4) solved | Q solved with axioms |
|---|---|---|---|
| LR (no PaperLib) | 0/14 | 0/4 | 0 |
| LRP (PaperLib search + import) | **2/14** (P08, P14) | 0/4 | **1** (Q01) |

* P08: `exact pauliXOp_comp_pauliXOp_comm i j` - the PaperLib lemma the original proof also used, surfaced by search.
* P14: solved with `Optimization.metricProj_eq_properCone_proj` from PaperLib module `ProjectedGradient`, which states the goal almost verbatim (the paper re-proved by hand something PaperLib already had = a real duplicate found by search). Standard axioms only.
* Q01: built from two PaperLib lemmas and the megatheorem `fox_neuwirth_disk_classifying_homotopyEquiv`; axiom check flagged `...megatheoremAx` -> counted as "solved with axioms", not plain solved.
* No run used `<import>PaperLib ...</import>`: in all successes the needed lemma was already in scope or the search gave the name. The import path itself was tested (smoke tests: standard-axiom lemma, megatheorem lemma, lazy fetch ~5 s) but not exercised by the model.
* Statistically weak: 18 goals, n=1 runs, one model, differences of 2-3 goals.

### Old bake-off goals that failed in the qwen LRX run (21 goals; arm LRXP)
Solved 2/21 (M11, M15), 0 with axioms, 0 PaperLib imports. Old qwen arms for comparison on the same goals: L solved M06, LR solved M20, LRX solved none of these (it solved M03 M05 M17 M19 R1 etc. earlier - those were not rerun). So PaperLib did not obviously help on Mathlib/repo-style goals - expected, since these goals are not about PaperLib material.

### Search evaluation (`eval_search.py`, 18 P/Q goals; query = goal statement + goal state)
Goals where a PaperLib lemma used by the original proof is in the top 8: 7/18 (BM25 only), 8/18 (BM25 + megatheorem embeddings; module-embedding stage incomplete). Typically found when the lemma name shares words with the goal (P05, P08, P15, Q01-Q04); missed when the proof uses generic API lemmas (`..._def`, `ext`, `subst`). Example NL queries return sensible PaperLib hits (Erdos-Ko-Rado, zeta zero-free regions, Kakeya, insoluble length). One query takes 2-5 s (SQLite, 6 GB file).

### Caveats / notable failures
* Spark contention (nemotron L runs, qwen LRX redo, Goedel pull, embeddings, my runs) cut generation to ~25 tok/s vs 76 solo; the 10-min wall-clock model budget then allows only ~2-4 turns with 6k-token thinking. Almost every run ends with a `chat total timeout` (budget cutoff) and many have 0 compiles (P01 P02 P09 P12, Q02 ...). This hits LR and LRP equally but makes absolute numbers pessimistic. Re-running on an idle Spark (or with a token-based budget) is the obvious next step.
* LRXP pass 1 crashed on 4 goals (embed timeouts) -> patched `agent_pl.py` with retry + BM25 fallback; pass 2 completed all 21.
* Duplicates in PaperLib: 12,946 theorem statements (>120 chars) occur verbatim under more than one name (14,727 extra copies) - useful for dedup/import tooling and a source of "free" lemmas.
* PaperLib statement errors: none identified (no systematic audit done). Q04's megatheorem has the same short name as the target in a different namespace (`PaperLib.NumberField.X` vs `NumberField.X`) - a naming hazard, handled by full-name matching.
* Incident: first extraction (5.7 GB) landed on /workspace's disk (/home/box is NOT the root disk) and filled it to 100% for ~3 min at ~09:55 PT; deleted immediately; running qwen logs were unaffected.

## Resume / rerun
`source $PAPERLIB_HOME/env.sh; cd autoagent/paperlib`
* P/Q: `nohup ./run_pq.sh > logs/run_pq.log 2>&1 &` (skips finished goals; `--redo` to force)
* LRXP old goals: `python3 agent_pl.py --model qwen3.6:35b --arm LRXP --jobs 2 M01 ...`
* embeddings (module docstrings finished; not used in the P/Q runs, so hybrid module search is untested end-to-end): `pl_emb.py mega|mod|main`
* table: `python3 summarize_pl.py`

Disk: $PAPERLIB_HOME ~25 GB (index 6.3 GB, clone 6.6 GB, lake cache 7.8 GB, project 3.7 GB, embeddings <0.2 GB); root disk 96 GB free.
