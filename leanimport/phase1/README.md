# Lemma transplant, phase 1 (lemma import assistant test)

Goal: take a lemma from another Lean 4 project, cut out the smallest set of project declarations it needs
(its "slice"), rewrite that slice against the target environment (`/workspace/leanmatch/env`: Lean v4.36.0,
Mathlib fc4f59e577feb1a4956671bc04ac18aaaf8cd842), compile it, and auto-fix what breaks.

Sources (same pins as `../upstream`): FLT @9b20655, carleson @f7487cc, Lean-Atiyah-Singer @687bb24
(Lean v4.35.0 / v4.36.0-rc1, so version drift is small here; phase 2 tests a stale repo).

## How it works (`py/transplant.py <case>`)
1. **Slice**: dependency closure of the lemma over the elaborated declaration table `data/<repo>.slim.json`
   (from `../upstream/lean/Upx.lean extract`: every constant with the constants used in its type and value).
   Auxiliary constants (`_proof_`, `match_`, `eq_1`, private names) map back to their source declaration.
2. **Generate**: for each source module that owns a slice declaration, copy only those declarations plus all context
   commands (`namespace/section/open/variable/set_option/attribute/notation...`, `py/chunk.py`), in topological
   order, as `Transplant/<case>/<Module>.lean` with `import Mathlib` and imports of the other slice modules. The repo's
   semantic `leanOptions` become `set_option` lines.
3. **Compile** each module with the target `lean`; write oleans to `lib/`.
4. **Auto-fix loop** (up to 12 rounds): deprecation warning → rename to the new name; `unknown namespace` in an
   `open` → remove that namespace (or drop the command); other errors in context commands → drop the command;
   `already declared` → use Mathlib's declaration; `Unknown identifier` that is a project declaration used only
   syntactically (e.g. in `simp only [..]`) → add it to the slice.
5. **Check**: `#print axioms` on the lemma (no `sorryAx`), `#check @lemma`.

Manual edits (`manual/<case>.json`) are text replacements applied before compiling; a case using them is tier B.

## Results (23 cases, `results.csv`)
| tier | meaning | cases |
|---|---|---|
| A (18) | compiles automatically, sorry-free | F1–F8, C1–C5, A1–A4, A7 |
| B (3) | compiles after 1–3 manual edits | A5 (heartbeat option), A6 (`induction` case name `h`→`ind`), S2 MemLp.memWLp (74 decls; `fun_prop` fallback) |
| C (2) | does not compile | S1 Rat.AdeleRing.isAddFundamentalDomain (106 decls): `SecondCountableTopology ((x : InfinitePlace K) → x.Completion)` not found; S3 relativeClass_eq_of_isIsomorphic (233 decls): `HMul (Matrix ..) (CStarMatrix ..)` instance missing |

Slice sizes: 13 cases are a single declaration; median 1, max 233. Automatic fixes used (distinct): 13 deprecation renames
(mostly the `enorm`→`eNorm` rename of 2026-11-06), 7 `open` namespace removals, 11 dropped context commands,
2 syntactic slice additions (S1 also has 2 manual instance additions, counted in its add-to-slice column). Columns of `results.csv`: case, source, declaration, pick, slice_decls, modules,
slice_lines, tier, compiles, sorry_free, rounds, secs, auto_fixes (category:count), manual_edits, failure_reason.

## Files
- `cases.json` test cases; `run_all.sh [ids]` reruns; `logs/<id>.log` compiler output; `logs/<id>.result.txt` result JSON;
  `logs/final_run.txt` summary of the last full run; `checks/` name checks; `py/phase1_report.py` rebuilds `results.csv`.
- `out/<id>/` (generated sources, state.json, result.json) is rebuildable with `run_all.sh`. Note: it was lost when the box was
  replaced (folders named `out` are not kept); the logs and `lib/` oleans survived. Phase 2 writes to `phase2/` folders not named `out`.

## Limits
- The slicer needs an elaborated declaration table of the source repo (the repo built at its own pin).
- Context commands are copied wholesale; unused `variable`s and notations can cause spurious errors.
- Instances found by type class search are in the proof term and so are in the slice, but instances needed only during
  elaboration of a changed proof are not.
- Phase 1 sources were 0–1 Lean versions behind the target, so it barely tests version drift.
