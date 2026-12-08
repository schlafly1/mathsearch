# Theorem verdict prototype — running notes (2026-12-06 PT)
- Code: llm.py (Ollama client, num_ctx 32768 always, streaming, 90 s idle abort, retries), search.py (PaperLib + Mathlib/other repos hybrid retrieval,
  RRF fusion, duplicate collapse), axioms.py (`#print axioms`, cache cache/axioms.json), verdict.py (pipeline + CLI), testset.json (26 claims), run_tests.py, summarize.py.
- Side index built: /srv/verdict/declidx.sqlite (fullname -> decl id/sorry for reuse/decls.sqlite; 644k rows). Nothing else written outside this folder
  except temp .lean files in /srv/paperlib/proj/AutoP (deleted after each check).
- Smoke test (EKR) 13:25 PT: PROVED via Mathlib Finset.erdos_ko_rado + PaperLib duplicate, 228 s (confirm step 135 s) -> added early stop after a
  high-confidence standard-axiom match.
- 13:32 PT: test run started: `nohup python3 run_tests.py > logs/run1.log 2>&1 &` (resumable; skips ids with runs/<id>.json; `--redo` to force).
- RESUME: same command. Then `python3 summarize.py` -> results.md / results.csv.
- 13:45 PT: built /srv/verdict/pldoc.sqlite (FTS5 over 2.49M PaperLib theorem docstrings, bold headline column; 21 s). First test run (P1,P2 UNKNOWN: retrieval misses; P3 hung on FTS OR-query with very common tokens) killed at ~13:44.
  Fixes: df-based token filter (fts5vocab, drop tokens in >3% docs), docstring BM25 ranker, junk-name penalty (witness/example/_def).
- 13:50 PT: headline embeddings: emb_headlines.py (276k PaperLib theorems whose docstring starts with **Name** + megatheorems/corollaries) -> /srv/verdict/emb/h_*.npy,
  2 workers (nohup, logs/emb_h0.log, emb_h1.log; resumable: `nohup python3 emb_headlines.py 0 2 &` and `... 1 2 &`). ~175 s/chunk/worker, 68 chunks -> ~1.7 h. search.py picks up new chunks automatically.
- 13:59 PT: recall check (recall.py): reference decl in candidate pool for 18/19 PROVED/COND/FALSE claims (F4 missed). Expansion now asks for usual names + docstring-style query; k=24.
- 14:00 PT: full test run 2 started: nohup python3 run_tests.py > logs/run2.log (old P1/P2/smoke in runs/old/).
- 14:07 PT (after interruption): run2 alive (P1-P3 done, all PROVED), emb workers alive.
- 14:25 PT: P5 retrieval took ~12 min: Spark stalled ~14:05-14:20 (qwen unloaded; embed workers hung after chunk 8). Tokenizer fix applied mid-run (trailing apostrophe 'Brooks'' dropped the key token; no fallback to near-universal tokens): NOT active in run2 (module already loaded); used by reruns.
- 14:48 PT: paused headline embedding workers (killed; resumable) to give the judge Spark to itself; run2 uses whatever chunks exist (~13/68, the search reloads chunks as they appear, so early claims saw fewer). C1-C2 CONDITIONAL correct; P1-P6 PROVED.
- 14:59 PT (after 2nd interruption): run2 alive, C3-C4 CONDITIONAL, C5 running.
- 15:38 PT: run2 progress: 15/26 done
- 15:55 PT: run2 failures so far: F1 UNKNOWN (confirm budget of 4 spent on mathematics_in_lean exercise copies (sorry/unchecked) and megatheorem-based "stronger" lemmas; Mathlib Nat.exists_infinite_primes never confirmed),
  F2 PROVED (!) — expansion "restated" the false claim as its correction (divergence) and the judge matched ¬LSeriesConverges as "exact".
  Fixes in code (NOT active in run2): faithful-restatement instruction; judge told CLAIM wins over restatement and ¬-statements are negation; confirm step sees only the claim;
  confirm queue prefers kernel-checkable non-megatheorem candidates, cap 6; teaching repos (mathematics_in_lean, math2001, GlimpseOfLean, ...) dropped from retrieval.
  Plan: after run2, rerun failures with fixes as run3 (runs3/), report both.
- 16:00 PT: README.md drafted (results placeholder).
- 16:17 PT: run2 23/26
- 16:40 PT: run2 done: 23/26 correct (24 acceptable). results.md/results.csv (= results_runs.*). run3 started (nohup, logs/run3.log, --out=runs3): F1 F2 F4 with the fixes.
- 17:06 PT: run3 done: F1 FALSE (weak evidence), F2 FALSE, F4 UNKNOWN. Combined 25/26 correct (results_runs_runs3.md/.csv). README filled. Headline embeddings resumed with 1 worker (nohup, logs/emb_h_resume.log; 16/68 chunks done) since no judge is running; kill with pkill -f emb_headlines.py if it slows queries. Not pushed to GitHub.

## Recall work (2026-12-07/08, PT)
- Part A (headline embeddings): /srv/verdict/emb was already complete when this work started: 68/68 chunks (h_0..h_67), 276,124 rows = the full
  `select ... where kind in (theorem,lemma,megatheorem) and private=0 and (doc like '**%' or mega or mega_cor)` set of paperlib.sqlite; DONE file written 12-07 19:25.
  search.py `emb_sets()` loads them (count-based reload) and `pl_hemb` is in both `lookup` and `verdict` retrieval (Searcher.search). Nothing to resume.
- Part B (paper repos): sources of formal-papers-2024/2025/2026 fetched into $PAPERS_HOME (= /srv/paperlib/papers/fp-<year>) with
  `git sparse-checkout add /arxiv/*/Papers/ /other/*/Papers/ ...` + `git checkout` (one batched blob fetch per repo, 12-07 22:59-23:09 PT):
  ~1.3 GB pack data downloaded in total (.git: 399/411/467 MB), 7.4 GB on disk with the working trees (2.3/2.4/2.7 GB).
- New files: build_paperdecls.py (extract theorems+deps -> $VERDICT_DATA/papdecl.sqlite: pdecl + FTS pp), emb_papers.py (nomic embeddings of the
  headline theorems -> $VERDICT_DATA/pemb/p_<k>.npy, resumable, 1-2 streams), build_papers.sh (wrapper, optional `--papers` in build_indexes.sh).
  search.py: pap_hit/pap_bm25/pap_emb fused into Searcher.search; hit source = "paper arXiv:<id>" (or "paper <dir-name>" for non-arXiv `other/` papers).
  axioms.py: paper hits get their status from formalization.yaml (status.axioms, sorry_count) + the textual megatheorem deps; never cached.
- Resume: `source /workspace/leanmatch/verdict_env.sh`; build: `python3 build_paperdecls.py` (10-15 min, log /srv/verdict/logs/papers_build.log);
  embeddings: `nohup python3 emb_papers.py > /srv/verdict/logs/emb_papers.log &` (skips finished chunks; check `ls /srv/verdict/pemb | wc -l`, DONE file).
- 23:48 PT status: papdecl.sqlite built (13,281 papers, 3,502,247 theorems, 5.4 GB, 212,450 headline theorems to embed). emb_papers.py running under nohup
  (pid 2745226, log /srv/verdict/logs/papers_build.log, ~160 s/chunk, 52 chunks, chunk 9 done at 23:47). eval_claims.json + eval_recall.py written; BM25-only
  eval done (found in top 10: 9 -> 18 of 27). Smoke verdict runs with paper hits OK (E3 UNKNOWN faithful; E1/E2 in /srv/verdict/e_*.md).
  TODO after embeddings DONE: eval_recall.py with embeddings, README (sections 4b/4c/5 + sizes), full 26-claim rerun (nohup run_tests.py --out=runs4), commit+push.
- 00:20 PT: code committed+pushed as b9ce9bd (before final eval/README numbers). Remaining: embeddings finish, eval with emb, runs4, final commit.
- 00:38 PT: resumed after interrupt; emb_papers still running under nohup (see log).
- 00:39 PT: user: skip the 26-claim run (other worker does it). After emb_papers finishes (~01:45 PT): eval_recall.py with embeddings, update README/NOTES, commit+push excluding NOTES_formalize.md/FORMALIZE.md.
- 01:37 PT: emb_papers finished (52/52 chunks, DONE 01:33:54). Started eval_recall.py with embeddings (/srv/verdict/logs/eval_emb.log).
- 01:45 PT: eval_recall.py with embeddings finished: found in top 10 of 27 scored claims: before 10, after 17 (keyword-only earlier: 9 -> 18). E1-E8 paper claims 0 -> 8.
  P5 loss (emb): expected PaperLib name pushed out by paper theorems; paper copy of Brooks at rank 7, top-1 is PaperLib Brooks. README 4d added. 26-claim run skipped per user.
  Next: commit README/NOTES/eval_recall_result.json (skip other worker's NOTES_formalize.md, FORMALIZE.md, results_runs_base.*, runs_base/, runs_fzm/), push.
- 01:47 PT: DONE. committed+pushed 61bd0d2 (README 4d, NOTES, eval_recall_result.json). Other worker's files left uncommitted.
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

