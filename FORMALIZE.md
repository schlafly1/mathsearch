# `--formalize`: translate the claim into Lean, then search by type and try to prove it

`formalize.py` adds a formal step to the verdict tool. Retrieval and the LLM judge match a claim to library
theorems by wording. This step instead writes the claim as a Lean statement and lets Lean decide.

```sh
python3 verdict.py --formalize "There are only finitely many prime numbers."      # judge + formal step, merged
python3 verdict.py --formalize --prove-secs 0 "claim"                             # skip the Goedel prover
python3 verdict.py --lookup --formalize "claim"                                   # fast lookup + formal step, no judge
python3 formalize.py "claim" [--json out.json] [--no-prove]                       # formal step alone
```

Needs, beyond the base tool: the Lean project in `$PAPERLIB_PROJ` (Mathlib v4.36.0 + PaperLib, as set up by
`build_indexes.sh --setup`), the judge model (qwen3.6:35b) as translator, and optionally the prover model
`hf.co/mradermacher/Goedel-Prover-V2-32B-GGUF:Q4_K_M` in the same Ollama (override with `GOEDEL_MODEL`).
All Ollama calls use `num_ctx` 32768. At most 2 Lean processes and 1 LLM stream run at a time.

## Steps
1. **Translate.** qwen writes up to 3 candidate Lean propositions for the claim, told to formalize it exactly as stated
   (never to add hypotheses or correct a false claim, and to quantify over `Type`, not `Type*`, so a counterexample can be
   plugged in). Each is compiled as `theorem _ : P := by sorry` against `import Mathlib` (plus PaperLib modules the
   translator asks for). Elaboration errors go back for up to 3 fix rounds, with real Mathlib names suggested for unknown identifiers.
2. **Fidelity check.** qwen back-translates each elaborated statement (pretty-printed by Lean, with binder types) into English
   without seeing the claim. A second call compares claim and statement: `match`, `partial` or `mismatch`.
   **Only proofs of `match` candidates count toward a verdict.** Others are still shown.
3. **Type-based search** on the (up to 2) faithful candidates:
   (a) `exact?` on P and on ¬P;
   (b) FTS over Mathlib/PaperLib statements by the elaborated type's head constants (instances dropped), reranked by constant overlap;
   (c) the top type matches plus the judge run's retrieval candidates are tried as closers for P and ¬P
   (`exact Foo`, `simpa using Foo`, `apply Foo <;> assumption`, ...), all compiled by Lean.
4. **Quick Goedel attempt** (default 360 s total) when 3 found nothing: Goedel-Prover-V2 32B gets the statement, or
   first the negation if qwen thinks the claim is false, with a capped thinking budget, a forced `</think>`, and up to 2 compiles.
5. **Axioms.** Every closed proof is followed by `#print axioms`: standard axioms → PROVED (FALSE for ¬P);
   `megatheoremAx` → CONDITIONAL (megatheorems listed). `sorry`, `axiom`, and `native_decide` are rejected.

**Merge with the judge:** a formal PROVED or FALSE overrides a judge UNKNOWN or CONDITIONAL. A formal CONDITIONAL overrides
UNKNOWN. When the formal result contradicts a judge PROVED or FALSE, the judge verdict is kept with a CONFLICT warning.
The JSON keeps both verdicts (`verdict`, `verdict_judge`) and the full formal record (`formal`).

## Evaluation (26 claims in testset.json, 2026-12-08 PT)

`run_tests.py --out=runs_base` (judge only), then `fz_tests.py` (formal step on top of each base run; writes `runs_fzm/`),
then `fz_summarize.py runs_base runs_fzm` → `results/formalize_before_after.md`.


Baseline: `runs_base/` (judge only, rerun 2026-12-07/08). With `--formalize`: `runs_fzm/` (formal step added on top of the same
base runs by `fz_tests.py`, which does the same merge as the CLI). Those per-run outputs are not kept in this repository (they are in the `pre-cleanup` tag).
Table: `results/formalize_before_after.md` and `results/formalize_before_after.csv` (`python3 fz_summarize.py runs_base runs_fzm`).

| class | n | correct before | correct after | acceptable before | acceptable after |
|---|---|---|---|---|---|
| paperlib_proved | 6 | 6 | 6 | 6 | 6 |
| conditional | 5 | 5 | 5 | 5 | 5 |
| mathlib | 4 | 3 | 4 | 3 | 4 |
| false | 4 | 3 | 3 | 4 | 4 |
| unknown | 4 | 4 | 4 | 4 | 4 |
| trap | 3 | 2 | 2 | 3 | 3 |
| **all** | 26 | 23 | 24 | 25 | 26 |

- The one change is **M3 (Cayley–Hamilton)**: judge UNKNOWN → PROVED, because `exact?` closed the translated statement
  (`exact fun R [CommRing R] m A => Matrix.aeval_self_charpoly A`, standard axioms).
- The formal step confirmed the judge on its own for F2 (FALSE, via PaperLib `not_summable_harmonicSeq`) and C2 (CONDITIONAL, Maynard megatheorem).
  It never contradicted the judge.
- F4 (every graph is 4-colourable) stays UNKNOWN (acceptable). Its Lean translation was faithful, but Goedel's counterexample attempt used the
  wrong name `CompleteGraph` and did not finish in the budget.
- F1: the standalone formal step found FALSE by a closer (`Nat.infinite_setOfPred_prime`), but in the eval the prover and the second candidate
  were skipped because the judge already said FALSE (the cross-check rule in `run_with_base`), and the type search alone did not close it.

**Translation fidelity:** 18/26 claims got at least one candidate that elaborates; 16/26 got one judged a match by the back-translation check;
42/45 elaborating candidates were judged a match. The 8 claims with no elaborating candidate are P4 (Dilworth), P5 (Brooks), C1 (4CT), C4, C5,
U1 (Kakeya), U2 (bunkbed), U3 (McKay): the translator used names that do not exist (e.g. `SimpleGraph.IsPlanar`, planar is
`PaperLib.FourColor.IsWagnerPlanar`) or notions hard to formalize, and 3–4 fix rounds did not recover.

**Time per claim:** judge only median 176 s. Formal step alone median 279 s (mean 404, max 1313). Judge + formalize median 477 s (mean 623).
Breakdown of the formal step (median): translate 102 s, fidelity 55 s, type search 38 s, Goedel 0 s (only run when the judge was not decisive; up to 690 s).

**Consistency caveat:** P1 ran with an older setting (two candidates + Goedel even though the judge said PROVED, 884 s); later claims with a
decisive judge verdict use one candidate and no Goedel.
