# --formalize (claim -> Lean) work notes (2026-12-07 PT)
- Env: `source /srv/verdict/fz/env.sh` (Ollama, PAPERLIB_HOME, VERDICT_DATA, DECLS/PREMISES).
- 23:10 PT: baseline rerun with current code: `nohup python3 run_tests.py --out=runs_base > logs/base.log 2>&1 &` (resumable; rerun same cmd).
- Plan: formalize.py (translate + compile-fix, back-translation fidelity, exact?, type-shape search, closer compile, Goedel quick try, #print axioms),
  hook `verdict.py --formalize`; eval: formal step run separately per claim into runs_fz/ (fz_tests.py), merged with runs_base/ by verdict.merge_formal.
- 23:35 PT: formalize.py written + verdict.py hook (--formalize, --prove-secs) + fz_tests.py (runs_fzm). Tests: F1 standalone -> FALSE via closer Nat.infinite_setOfPred_prime (240 s, no prover).
  F4: universe-polymorphic `Type*` blocked the K5 counterexample -> translator now forced to `Type`; pp.funBinderTypes for back-translation; believed-true ordering for Goedel.
- COMMIT CAUTION: the other worker edits the same working tree (axioms/config/lookup/search/verdict.py uncommitted). Commit only my files + my verdict.py hunks (git apply --cached).
- 23:55 PT: fixes: DIAG regex for `error(lean.xxx):`, instance/projection constants dropped from type search, Goedel 80% budget to believed direction, max 1 fix after 2 candidates elaborate, comment-stripped banned check, shortest faithful candidate first.
  Standalone tests (pre-fix): F4 no result (Goedel K5 attempt failed), F2 no result (Goedel close on ¬Summable, out of time).
- 23:55 PT: FULL EVAL started: `nohup python3 fz_tests.py > logs/fz_run.log 2>&1 &` (waits for runs_base/<id>.json; resumable; rerun same cmd). Then `python3 summarize.py runs_base`, `python3 summarize.py runs_fzm`, `python3 fz_summarize.py`.
- 00:20 PT: fz eval restarted (appending logs/fz_run.log) after: thinking-JSON fallback (P1 crashed once on no-JSON compare), and run_with_base skips Goedel + uses 1 candidate when the judge verdict is already PROVED/FALSE. P1 done with old settings (884 s).
- 00:40 PT: baseline runs_base done (26/26); fz eval at P6 (5/26 done), ETA ~03:00 PT. Next: summarize, commit (blob-staging my verdict.py hunks), report.
- 00:45 PT: code pushed as 2577082 (verdict.py hooks went in with the other worker's b9ce9bd). fz eval still running (nohup fz_tests.py, pid 2817908); rerun same cmd if dead. Remaining: wait, summarize, push results, final report.
- 01:30 PT: fz eval 15/26 (M3: judge UNKNOWN -> formal PROVED). fz_tests pid 2817908 alive.
- 03:10 PT: fz eval 25/26 (T3 running since 03:04), ETA ~03:15-03:25 PT.
- 03:12 PT: fz eval 25/26, T3 started 03:04 (on Ollama). 8/25 claims got 0 elaborating candidates (unknown names like SimpleGraph.IsPlanar, harder notions). F1 in eval skipped Goedel because judge was FALSE; earlier standalone (pre-fix) found F1 FALSE by closer.
- 03:30 PT: T3 done 03:24, ALL_DONE 26/26. Table in results_formalize.md; FORMALIZE.md + README 4e updated. Committing.
