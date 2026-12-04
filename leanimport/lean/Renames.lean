import Lean
/-! Dump every deprecated constant with its replacement and `since` date, as TSV: old \t new \t since.
Run inside a workspace:  lake env lean --run Renames.lean <out.tsv> <Root,Root2> -/
open Lean

unsafe def main (args : List String) : IO UInt32 := do
  let [outPath, roots] := args | IO.eprintln "usage: out roots"; return 1
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let env ← importModules ((roots.splitOn ",").filter (· ≠ "") |>.toArray.map fun r => ({module := r.toName} : Import)) {} (loadExts := true)
  let h ← IO.FS.Handle.mk outPath .write
  let mut n := 0
  for (c, _) in env.constants.map₁.toList do
    if let some e := Linter.deprecatedAttr.getParam? env c then
      let nw := (e.newName?.map toString).getD ""
      let since := e.since?.getD ""
      h.putStrLn s!"{c}\t{nw}\t{since}"
      n := n + 1
  h.flush
  IO.eprintln s!"renames done: {n}"
  return 0
