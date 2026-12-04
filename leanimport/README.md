# Lemma import assistant (transplant phase 2)

Takes a declaration from any Lean 4 repo, cuts out the smallest set of project declarations it needs (the slice),
rewrites it for the target Lean + Mathlib (`/workspace/leanmatch/env`, Lean v4.36.0, Mathlib fc4f59e5), compiles it,
fixes what it can automatically, and writes a report of the changes and what is left.

## Usage
```
cd /workspace/leanmatch/transplant/phase2
python3 -m transplant.cli --repo <source repo> --decl <full declaration name> --out <dir> \
    [--decls <table.jsonl>] [--build] [--target /workspace/leanmatch/env] \
    [--imports original|mathlib] [--subst [--analysis analysis.jsonl]] [--repair N] [--manual edits.json]
```
- `--decls`: the source repo's declaration table (name → module, line, constants used). Make one with
  `lake env lean --run lean/Deps.lean <out.jsonl> <RootModule,...> <prefix,...>` inside the built source repo, or pass
  `--build` to let the CLI run `lake exe cache get`, `lake build <declaring module>` and the extraction itself (the source
  repo's own toolchain and Mathlib pin are downloaded; this runs the repo's lakefile).
- `--imports original` (default): every generated module imports the Mathlib modules its source module (and its
  project imports) imported, with deprecated/moved modules remapped. `mathlib` uses `import Mathlib` (slower, and it can
  clash: same-named Mathlib declarations, or extra instances such as `CStarMatrix`'s, change elaboration).
- `--subst`: definition substitution (replace project declarations that Mathlib already has; drop Prop instances
  that Mathlib's instance search finds) before compiling.
- `--repair N`: bounded repair loop on the first remaining error (N attempted edits).
- `--manual`: JSON list of `[chunk-key | "<Module>:*" | "*", old, new, ("re")]` text edits applied before compiling.

Outputs in `<out>`: `src/<NS>/...` (one file per source module), `<Decl>.lean` (all modules concatenated in one file,
compile-checked), `report.md`, `result.json`, `state.json` (every edit, so a run is reproducible), `compile.log`.
Exit code 0 if the declaration compiles sorry-free.

Batch form used for the experiments: `python3 -m transplant.batch <cases.json> <workdir> [--subst] [--repair N] [ids]`;
`python3 -m transplant.tables <workdir> <out.csv>` collects results.

## What the automatic fixer does (transplant/fixer.py)
deprecation warning → new name · rename table (4352 deprecations at the source pin + 6601 in the target, from
`lean/Renames.lean`, chained, kept only if the final name exists; `data/renames_*.tsv`) · field renames ·
structure field renames (`x is not a field` + `Fields missing: y`) · induction/case tag renames · names that moved
module → add the import · names that now resolve differently → write the full new name · deprecated/split Mathlib
modules → new imports · `import Mathlib` name clash → source imports · `open` of namespaces that only existed in
non-slice declarations · dropping unneeded context commands · notations and syntactic-only names → add their
declaration to the slice · `@[simp]` lemmas of slice modules whose closure is inside the slice (rfl-lemmas used by
`simp`/`dsimp` leave no trace in proof terms) · structure constructors (field types) are in the closure.

## Repair loop (transplant/repair.py)
For the first error: toggle `backward.isDefEq.respectTransparency`, raise `synthInstance`/`maxHeartbeats`, wrap a
predicate in `Set.ofPred` (Mathlib made `Set` a structure on 2026-07-09), drop a no-op `simp`, replace a failing tactic
with `simp_all`/`aesop`/`exact?` (an `exact?` result is replaced by the term Lean suggests), append `all_goals aesop`.
An edit is kept only if the first error moves later (measured from the end of its declaration, so inserted lines
don't count as progress) or disappears. Every attempt is logged in `state.json` (`repair_log`).

## Limits
- Needs the source repo built at its pin to extract the declaration table (minutes plus a Mathlib cache of ~5 GB
  for a Mathlib-based repo). No source-only slicer yet.
- Context commands (`variable`, `open`, notation) are copied wholesale and pruned only on errors.
- Substitution trusts names: theorems and Prop instances are safe (proof irrelevance, and the compiler checks);
  defs are only substituted when their pretty-printed types agree, and their bodies are not compared.
- The repair loop is shallow; semantic API changes (Set as a structure, changed simp sets, refactored instances)
  usually need a person or an LLM agent. Hand/agent repairs go in `agent_repairs/<case>.json` with a reason.
- The final check is `#print axioms` on the target (no `sorryAx`); the transplanted statement is not compared to the original.
