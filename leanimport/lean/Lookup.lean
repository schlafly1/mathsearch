import Lean
/-! Look up names in an environment. Input: one name per line. Output TSV: name \t kind \t module \t type (pretty, one line)
for names that exist (missing names are omitted). With `--all <prefix>` instead of a file: dump all names under a module prefix
(name \t kind \t module, no types).
  lake env lean --run Lookup.lean <names.txt|--all:Mathlib> <out.tsv> <Root,Root2> -/
open Lean Meta

def kindOf : ConstantInfo → String
  | .thmInfo _ => "thm" | .defnInfo _ => "def" | .axiomInfo _ => "axiom" | .opaqueInfo _ => "opaque"
  | .inductInfo _ => "induct" | .ctorInfo _ => "ctor" | .recInfo _ => "rec" | .quotInfo _ => "quot"

unsafe def main (args : List String) : IO UInt32 := do
  let [inp, outPath, roots] := args | IO.eprintln "usage: names out roots"; return 1
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let env ← importModules ((roots.splitOn ",").filter (· ≠ "") |>.toArray.map fun r => ({module := r.toName} : Import)) {} (loadExts := true)
  let h ← IO.FS.Handle.mk outPath .write
  let modOf (c : Name) : String := match env.getModuleIdxFor? c with
    | some i => (env.header.moduleNames[i.toNat]!).toString | none => ""
  if inp.startsWith "--all:" then
    let pfx := (inp.drop 6).toString
    for (c, ci) in env.constants.map₁.toList do
      let m := modOf c
      if m.startsWith pfx && !c.isInternal then h.putStrLn s!"{c}\t{kindOf ci}\t{m}"
    h.flush; return 0
  let names := (← IO.FS.lines inp).filter (· ≠ "")
  let ctx : Core.Context := { fileName := "<lookup>", fileMap := default, maxHeartbeats := 0 }
  let st : Core.State := { env := env }
  for s in names do
    let n := s.toName
    let some ci := env.find? n | continue
    let pp ← try
        let (f, _) ← ((ppExpr ci.type).run' {} {} : CoreM Format).toIO ctx st
        pure ((toString (f.pretty 100000)).replace "\n" " ")
      catch _ => pure ""
    h.putStrLn s!"{n}\t{kindOf ci}\t{modOf n}\t{pp}"
  h.flush
  return 0
