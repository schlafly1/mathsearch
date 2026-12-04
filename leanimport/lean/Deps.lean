import Lean
/-! Minimal, version-tolerant declaration-dependency extractor (for the transplant slicer).
Run inside a repo workspace:  lake env lean --run Deps.lean <out.jsonl> <Root,Root2> <prefix,prefix>
One JSON line per constant from modules whose name starts with a prefix:
  {name, module, kind, line, tconsts, vconsts, inst}. Imports happen at runtime, so only `Lean` is needed. -/
open Lean Meta

def dedup (a : Array Name) : List Name := (a.foldl (fun (s : NameSet) n => s.insert n) {}).toList

def kindOf : ConstantInfo → String
  | .thmInfo _ => "thm" | .defnInfo _ => "def" | .axiomInfo _ => "axiom" | .opaqueInfo _ => "opaque"
  | .inductInfo _ => "induct" | .ctorInfo _ => "ctor" | .recInfo _ => "rec" | .quotInfo _ => "quot"

unsafe def main (args : List String) : IO UInt32 := do
  let [outPath, roots, pfx] := args | IO.eprintln "usage: out roots prefixes"; return 1
  let prefixes := (pfx.splitOn ",").filter (· ≠ "")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let env ← importModules ((roots.splitOn ",").filter (· ≠ "") |>.toArray.map fun r => ({module := r.toName} : Import)) {} (loadExts := true)
  let h ← IO.FS.Handle.mk outPath .write
  let mut n := 0
  for (c, ci) in env.constants.map₁.toList do
    let some idx := env.getModuleIdxFor? c | continue
    let m := (env.header.moduleNames[idx.toNat]!).toString
    unless prefixes.any (fun p => m == p || m.startsWith (p ++ ".")) do continue
    let tcs := dedup ci.type.getUsedConstants
    let vcs := match ci.value? (allowOpaque := true) with
      | some v => dedup v.getUsedConstants | none => []
    let ctx : Core.Context := { fileName := "<deps>", fileMap := default }
    let st : Core.State := { env := env }
    let line ← try
        let (r, _) ← (findDeclarationRanges? c : CoreM (Option DeclarationRanges)).toIO ctx st
        pure (match r with | some x => x.range.pos.line | none => 0)
      catch _ => pure 0
    let isInst := (instanceExtension.getState env).instanceNames.contains c
    h.putStrLn (Json.mkObj [("name", toJson c.toString), ("module", toJson m), ("kind", toJson (kindOf ci)),
      ("line", toJson line), ("tconsts", toJson (tcs.map toString)), ("vconsts", toJson (vcs.map toString)),
      ("inst", toJson isInst)]).compress
    n := n + 1
  h.flush
  IO.eprintln s!"deps done: {n} constants"
  return 0
