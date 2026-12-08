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

## Evaluation
`run_tests.py --out=runs_base` (judge only), then `fz_tests.py` (formal step on top of each base run; writes `runs_fzm/`),
then `fz_summarize.py` → `results_formalize.md`.
