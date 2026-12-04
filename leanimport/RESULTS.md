# Phase 2 results (2026-12-04)
Target: Lean v4.36.0, Mathlib fc4f59e5. Details in work_final/ (NOTES_progress.md, drift_results.csv, stress_*.log).

## Version drift: equational_theories @02b063b (~7 Lean versions behind)
12 lemmas: A (automatic) 8, B (automatic repair loop) 1 (E1), C 3.
- E3, E4: Mathlib made `Set` a structure (2026-07-09); proofs using funext on sets break.
- E9: simp-set drift after a Catalan module split; unsolved goal.
Fix types seen: module renames, deprecations, induction case-tag renames (cons₂ -> cons_cons), field renames,
missing context declarations, open/variable pruning.

## Stress cases (phase-1 tier B/C)
- S3 (Atiyah-Singer, 233 decls): compiles with source-module imports; the phase-1 failure came from `import Mathlib`
  pulling in a CStarMatrix HMul instance. Substitution 233 -> 232.
- S2 (MemLp.memWLp, 80 decls): compiles after substitution 80 -> 79.
- S1 (adele fundamental domain, 119 decls): compiles after 2 agent repairs (agent_repairs/): a lost
  SecondCountableTopology instance on InfinitePlace.Completion, and a proof rebuilt for the changed Completion norm API.
Definition substitution only removed 1-3 decls per case: the project defs are mostly genuinely new.

## CLI
`python3 -m transplant.cli` demoed on exists_greedy_chain, freshGenerator_not_in_span, memWLp (cli_demo/). See README.md.
