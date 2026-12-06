# Automated Lean proof agent (2026-12-05, PT)

Fully automated compile-loop agent, no human in the loop, using local models on spark-2251. Same 26 goals as the earlier bake-off (JSON copies in `goals/`; the Lean project used to compile them is not in this repo — set `COPILOT_DIR` / `LEANMATCH_ROOT`).

## Setup
- **spark-2251** (user wrote "spark-2551"; that name does not resolve). Ollama **0.40.21** after the upgrade. The agent talks to Ollama through the `OLLAMA_HOST` (or `OLLAMA_URL`) environment variable, default `http://127.0.0.1:11434`. On the tailnet, set e.g. `export OLLAMA_HOST=http://spark-2251:11434`. Always pass `num_ctx=32768`: the new default is the model's max (262k) and loading `mistral-medium-3.5` (80 GB) with it OOM-killed `ollama.service` at 03:47 PT (it auto-restarted). On the server itself Ollama was bound with `OLLAMA_HOST=0.0.0.0`.
- Nothing was installed or pulled on Spark. All 17 already-installed models load and answer with that `num_ctx`. Probe tokens/s (short Lean prompt): qwen3.6:35b 76, nemotron3:33b 75, nemotron-3.5-lightning 63, laguna-xs.2 47, llama3.1 44, qwen3.8 30, gemma4:12b 29, laguna-s-2.1 26, nemotron-3-super:120b 22, muse-glimmer / granite4.x ~11–12, gemma4:31b 9, qwen3.6:27b 5, mistral-medium-3.5 3. Also present: lfm2.5:8b, nomic-embed-text (274 MB).
- **Model used here:** `qwen3.6:35b` (23 GB; fastest of the stronger models, and it produced Lean 4 syntax in the probe). `nemotron3:33b` is running as a second model after this write-up and is not in the table below.


## Environment and data (not all shipped in git)

Set these before running. See `config.py` for the full list.

| Variable | Default | What |
|---|---|---|
| `OLLAMA_HOST` or `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama base URL (scheme added if omitted) |
| `LEANMATCH_ROOT` | `/workspace/leanmatch` if that tree exists | Sibling tree with `copilot/`, `reuse/`, `transplant/` |
| `COPILOT_DIR` | `$LEANMATCH_ROOT/copilot` | Lean v4.36.0 bake-off project (`proj/`) used to compile proofs |
| `DECLS_SQLITE`, `PREMISES_SQLITE` | under `$LEANMATCH_ROOT` | Cross-repo and Mathlib FTS indexes (not in git) |
| `PAPERLIB_HOME` | `/srv/paperlib` | PaperLib clone, sqlite index, embeddings, Lake project (not in git) |

Rebuildable and bulky files are gitignored: `emb/`, `repos/`, `cache/`, `*.sqlite`, `*.npy`, `.lake/`, raw `logs/*.log`. This checkout includes source, eval goal JSONs, `results.csv`, and compact run JSON under `runs/`.

## Arms
For each goal: retrieve (optional) → ask the model for a tactic proof → compile with `lake env lean` in `copilot/proj/` → feed errors back. Budget: ≤10 compiles, ≤10 minutes of **model** time (Lean compile time is not counted; R/X files can take 60–120 s each to elaborate on this 15 GB box), ≤24 turns. `sorry` / `admit` / new axioms / `native_decide` are rejected. A solved file must compile with no errors, no `sorry`, and only standard Mathlib axioms (`propext`, `Classical.choice`, `Quot.sound`).

| Arm | What |
|---|---|
| L | model + compile loop only |
| LR | L + retrieval: BM25 over Mathlib/Batteries statements plus `nomic-embed-text` cosine search (292k decls). Hits are restricted to modules already imported by the goal, so the target theorem cannot leak. The model also has a `<search>` tool. |
| LRX | LR + other-repo lemmas in retrieval and an `<import>` tool that copies a lemma (and same-repo deps) from a shallow clone at the SHA in `reuse/data/decls.sqlite`. |

`python3 agent.py --model qwen3.6:35b --arm L|LR|LRX` is resumable (skips finished goals; reruns those that died with an LLM error and 0 compiles). Logs are in `runs/<model>/<arm>/<id>.json`.

**Comparability note:** mid-run, two cheap fixes were added and only affect processes started after them. (1) Streaming chat with a 90 s inactivity abort, after Ollama non-stream calls stalled (M01/M02 were not a prompt-size issue). (2) After 2 consecutive `<search>`/`<import>` turns the model is forced to submit a `<proof>`. L and most of LR used the old code; LRX used the search cap. A later, more lenient import-name parser was then used only for an LRX rerun of X1–X3 (see below).

## Results (qwen3.6:35b, one run per arm)

Every success is a file that compiles with no errors and no `sorry`.

| Arm | All (26) | Mathlib (18) | Repo (5) | Cross-repo (3) | avg wall / model time |
|---|---|---|---|---|---|
| L | **3/26** | 3/18 | 0/5 | 0/3 | 573 s / 482 s |
| LR | **5/26** | 5/18 | 0/5 | 0/3 | 736 s / 341 s |
| LRX | **5/26** | 4/18 | 1/5 | 0/3 | 561 s / 333 s |

Solved:
- L: M03 (1 compile, 40 s), M05 (2, 81 s), M06 (1, 150 s).
- LR: M03, M05, **M17, M19, M20**. M06, which L solved, failed here.
- LRX: M03, M05, M17, M19, **R1** (3 compiles, 222 s). M20, which LR solved, failed here. X1–X3 stayed 0/3 after a rerun with a looser import-name parser (original LRX logs kept in `runs/qwen3.6_35b/LRX_v1_strictimport/`; see below).

Per-goal data: `results.csv` (long form) and `results_wide.csv`. Raw logs: `runs/qwen3.6_35b/<arm>/`.

## Comparison to the earlier bake-off

| Arm | What | All (26) |
|---|---|---|
| A | built-in tactics (`exact?`, `aesop`, `grind`, `simp_all`) | 0/26 |
| B | LeanCopilot `search_proof` | 1/26 |
| C | LLMLean + granite4.1:30b | 0/26 |
| D | hand-driven agent, no retrieval (X* not run) | 20/23 |
| E | D + retrieval + cross-repo import | 26/26 |
| **this test, L** | automated qwen3.6:35b, compile loop | **3/26** |
| **this test, LR** | + current-Mathlib retrieval | **5/26** |
| **this test, LRX** | + cross-repo import | **5/26** |

D and E remain an upper bound: they were done by the same agent that built the benchmark. This test is the fair automated comparison. A current local 35B model with a compile loop beats LeanCopilot and LLMLean+granite on these goals (3–5 vs 0–1), but it is far behind the hand-driven agent (20–26). Retrieval helped a little (three extra Mathlib goals: M17, M19, M20). Cross-repo import added R1 and did not solve X1–X3, including after the import-parser rerun.

## Failure modes
On 222 failed compiles: unknown identifier/constant 111, unsolved goals 35, rewrite failed 25, type mismatch 19, instance synthesis 6, other 26. The dominant problem is guessing the wrong or outdated lemma name and then not recovering, even when retrieval listed a useful name.

Other patterns:
- **Budget, not compile cap:** 57 of 60 unsolved runs ended on the 10-minute model-time limit (often after an Ollama stall on the last call). Only 3 hit the 10-compile cap. 115 of 417 model turns hit the 6144-token thinking cap.
- **Search loops:** especially on LR (no search cap), the model could spend the whole budget on `<search>` and never compile (M04, M07, R1, R2, R5, …). The 2-search cap on LRX forced more compiles but did not raise the solve count much.
- **Import syntax and deps (X*):** on the first LRX pass the model tried to import `lintegral_lintegral_pow_swap_rpow` from carleson but passed a path-like name that the strict parser rejected. A looser parser (`REPO NAME`, bare name, or path-like) was then used for an X1–X3 rerun: still **0/3**, and none of the three used a compile. On X1 the parser now resolved the name, but the importer refused because the lemma's dependency closure includes `MeasureTheory.lintegral_lintegral_pow_swap`, which is the goal itself. X2 and X3 never issued a valid import (search cap, then stall or a `sorry` that was rejected). So cross-repo import is still unproven on these three goals; a useful next fix would be to import helpers while omitting the goal-named dependency.
- The model sometimes inserts `sorry` (rejected without compiling) or Lean-3-ish tactics, but unknown names are the main issue.

## Recommendation
A compile-loop agent with current-Mathlib retrieval is the right shape, but **qwen3.6:35b is not a strong enough prover** for recent Mathlib / FLT / Carleson goals. Retrieval is a real but small gain. Cross-repo import is still the distinctive tool, but it did not help on X1–X3 even after loosening the name parser: on X1 the needed lemma depends on the goal, and on X2/X3 the model never completed an import+compile.

Goedel-Prover-V2-32B Q4_K_M was pulled and tested (see the section below). It is a better prover than qwen3.6:35b on these goals (6/26 vs 5/26 on LRX; plus M06 and M20 that qwen LRX missed), but still far behind the hand-driven agent, and most of its 20-minute budget is spent thinking rather than self-correcting. The remaining distinctive bet is better use of imported cross-repo lemmas (X* still 0/3).

## Paths
This folder — `README.md`, `NOTES.md`, `results.csv`, `results_wide.csv`, `agent.py`, `agent_goedel.py`, `retrieval.py`, `importer.py`, `config.py`, `goals/`, `runs/qwen3.6_35b/{L,LR,LRX}/`, `runs/goedel32b/{L,LRX}/`. PaperLib work is in `paperlib/`. Embeddings (`emb/`) and repo clones (`repos/`) are built locally and not committed.

## Goedel-Prover-V2-32B (2026-12-05/06, PT)

Pulled (user-approved, only this model) as `hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M` (mradermacher quant of Goedel-LM/Goedel-Prover-V2-32B). 19 GB on disk, 37 GB resident with `num_ctx=32768`. Spark had 2.3 TB free. The first `ollama pull` died at 81% (`max retries exceeded: EOF`); a resume finished at 14:44 PT. Nothing else was pulled or installed. The nemotron3:33b runs were stopped to free slots; the PaperLib worker was not touched.

**Prompt mode** (`agent_goedel.py`): not tool-calling. Whole-proof generation in the official "Complete the following Lean 4 code" format, then self-correction rounds that paste Lean errors in `<error>` markers. Retrieval (LR/LRX) is a short `-- Useful lemmas` comment block. Cross-repo imports (LRX) are chosen and compiled by the harness (top other-repo hits, keep those that compile with a `sorry` proof; ≤4 check compiles, not counted in the 10). Budget: ≤10 compiles (same as qwen), **≤20 min model time** (qwen: 10 min), `num_predict` 6000 + a forced-answer continuation of ≤2500 tokens if thinking ends with no code. `think=True` (Goedel's template always opens `<think>`; Ollama returns the answer in `thinking`).

**Importer fix:** a borrowed lemma whose dependency closure contains the goal's short name is no longer refused wholesale. Goal-named lemmas and anything that transitively uses them are excluded; other helpers are still imported. For X1, requesting `lintegral_lintegral_pow_swap_rpow` now imports `ENNReal.le_of_rpow_le` (and three other carleson helpers; 81 lines) instead of failing.

**Plan actually run:** LRX on all 26, then L only on the LRX-solved goals plus 5 others (`M03 M05 M06 M19 M20 R1 M17 M01 M10 M12 R2`). LR was skipped. An early 900 s / 10k-token thinking-cap pass (almost no compiles) is archived in `runs/goedel32b/LRX_v1_900s_cap/` and `LRX_v2_10k_noforce/`; the numbers below are the v3 forced-answer runs.

### Results

| Arm | Scope | Solved | Mathlib | Repo | Cross-repo | avg wall |
|---|---|---|---|---|---|---|
| Goedel LRX | all 26 | **6/26** | 5/18 | 1/5 | 0/3 | 1234 s |
| Goedel L | 11-goal subset | **2/11** | 2/9 | 0/2 | n/a | 1123 s |
| qwen L | all 26 | 3/26 | 3/18 | 0/5 | 0/3 | 573 s |
| qwen LR | all 26 | 5/26 | 5/18 | 0/5 | 0/3 | 736 s |
| qwen LRX | all 26 | 5/26 | 4/18 | 1/5 | 0/3 | 561 s |

Solved:
- **Goedel LRX:** M03 (1 compile, 423 s), M05 (1, 224 s), M06 (1, 1007 s), M19 (1, 175 s), M20 (1, 238 s), R1 (3, 725 s).
- **Goedel L (subset of 11):** M03 (1, 212 s), M05 (1, 230 s). Failed where LRX succeeded: M06, M19, M20, R1. Also failed: M17, M01, M10, M12, R2 (2 compiles, 1367 s).
- qwen LRX was M03, M05, M17, M19, R1. Goedel LRX adds **M06 and M20**, misses **M17**. Intersection: M03, M05, M19, R1.

On the overlapping subset, retrieval+import helped Goedel more than the compile loop alone: LRX 6 vs L 2 on the same solved set, because several LRX solves came from a complete first generation (`done=stop`), while the matching L runs hit the thinking cap and had to use a forced, weaker continuation.

### X1–X3
Still **0/3**. The importer fix did its job on X1 (81 lines of carleson helpers, goal-named deps excluded) and X3 (63 lines from FLT, including `exists_nonZeroDivisor_mul_eq_algebraMap`). X2: four import-check compiles, none kept. The model did not use the imported lemmas to close the goals: X1 and X2 ended with a forced answer containing `sorry` (rejected, 0 compiles); X3 compiled once and failed on unknown constants (`AdjoinRoot.isDomain`, `AdjoinRoot.isField`) plus a stray `#print`.

### Speed
Smoke test (trivial `a*a ≤ b*b`): load 4.1 s, **5.3–5.9 tok/s**. During the run, ~5 tok/s while PaperLib's qwen jobs shared the GPU, ~8 tok/s after they finished. A 32B dense Q4 on GB10 is slow; hard goals typically used the full 20-minute budget. Solved easy goals were 3–7 min.

### Failure modes
The limiter is **thinking length, not the compile cap**. Without the forced-answer continuation, 8 of the first 10 LRX goals produced no code at all. With it, almost every goal compiles at least once, but most of the 20 minutes is spent on chain-of-thought, so self-correction usually gets only 1–2 (rarely 4–5) compiles, not 10.

On LRX compiles: unknown identifier/constant 13, unsolved goals 5, other 15, plus 22 answers rejected for `sorry`. Six LRX goals still had 0 compiles (M04, R2, R3, R4, X1, X2 — mostly `sorry` in the forced answer, or no parseable proof). Same pattern on L: unknown names and unsolved goals, with several `sorry` rejections.

### Caveats
- Goedel was given **20 min** of model time vs **10 min** for qwen; not a like-for-like budget.
- Goedel L is a 11-goal subset, not all 26; LR was not run.
- One run per goal. Mid-run harness changes (streaming, forced answer, importer) mean early aborted v1/v2 records are not in the table.
- `model_secs` in some JSON files is inflated (double-count when output was salvaged); prefer `wall_secs`.

Per-goal data is in `results.csv` (qwen and Goedel rows). Raw logs: `runs/goedel32b/{L,LRX}/`, `logs/run_goedel_{L,LRX}.log`, `logs/goedel_smoke.txt`.
