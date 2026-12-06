# PaperLib arm — running notes (2026-12-05 PT)
- Big data lives on the ROOT disk at /srv/paperlib (sudo-created, owned by box). /home/box is on the /workspace disk (vdb), NOT root!
  /home/box/paperlib -> /srv/paperlib symlink; /tmp/fp -> /srv/paperlib/fp (formal-papers clone 73c76b4).
- 09:55 PT INCIDENT: my first extraction (5.7 GB sqlite) + package copy went to /home/box (vdb) and filled /workspace to 100% for ~3 min.
  Deleted immediately. Running qwen LRX goals M04/M06 were mid-run then -> check their json for 'No space' errors and rerun if affected.
- Mathlib v4.36.0 tag == fc4f59e (identical to our env). TauCeti d91980b, cslib 22b3963, cslib-frontier 3edaa3e cloned to /srv/paperlib/pkgs.
- PaperLib prebuilt cache: public GCS formal-papers-cache, tc/leanprover--lean4---v4.36.0 scope, one .art (ltar) per module, ~136 KB avg,
  full lib ~11.6 GB compressed -> plan: Lake lazy fetch (`lake cache get --mappings-only`) so only needed modules download.
  TauCeti cache at https://cache.taucetiproject.org (revisions manifest ok, no module manifest). cslib: no cache (source build).
- pl_extract.py -> /srv/paperlib/data/paperlib.sqlite (decl, imp, FTS p).
- 10:00-10:30 PT: built /srv/paperlib/proj (Lake project = formal-papers lakefile + AutoPre/Papers libs; packages copied from leanmatch/env (same Mathlib),
  TauCeti/cslib/cslib-frontier clones). LAKE_CONFIG=/srv/paperlib/lake-config.toml (services fp=GCS, tauceti=R2), LAKE_CACHE_DIR=/srv/paperlib/lakecache,
  `lake cache get --mappings-only` done for FormalPapers + TauCeti -> `lake build <PaperLib module>` lazily FETCHES only needed oleans (seconds). source env: /srv/paperlib/env.sh
- Index: /srv/paperlib/data/paperlib.sqlite: 4,753,888 decls (3.75M public; 629 megatheorems; 4,058 megatheorem_corollary), moddoc (85,800 module docstrings), imp, FTS p.
- Embeddings (pl_emb.py, 1 request at a time ~9 docs/s while qwen runs): mega+cor (4,601) DONE; module docs (85,800) running -> /srv/paperlib/emb/mod_*.
- Goals: P01-P16 (paper goals from fp-2025/2026, P07/P11 dropped: split fail / paper module fails to build), Q01-Q04 (PaperLib megatheorem_corollary goals; key megatheorem
  is in an imported module). All 18 pass oracle (paperlib/cache/*.json). Q04's megatheorem has the SAME short name as the target (PaperLib.NumberField.X vs NumberField.X).
- agent_pl.py: arms LR / LRP / LRXP. Checked M04/M06 LRX logs: no disk-full damage (genuine compile errors).
- RESUME: `cd paperlib && nohup python3 agent_pl.py --model qwen3.6:35b --arm LRP --jobs 2 P01 ... > logs/run_LRP.log 2>&1 &` (skips finished goals)
- 10:40 PT: run_all.sh started (nohup, logs/run_all.log): waits for QWEN_DONE (autoagent logs/summary_qwen.txt) -> LRXP on old goals failed in qwen LRX (jobs 2)
  -> waits for module embeddings done -> LR and LRP on P/Q goals concurrently (jobs 1 each) -> summarize_pl.py -> ALL_DONE.
  If it dies: rerun ./run_all.sh (agent_pl skips finished goals). plretrieval reloads module embeddings when new chunks appear.
- Search example (BM25): "Erdos Ko Rado intersecting family" -> 8 hits, EKR proved >=4 times in different PaperLib modules (duplication).
  PaperLib RiemannZeta.exists_vinogradov_zero_free_region imports with standard axioms only (kernel-checked).
- 10:41 PT (after interruption): all my jobs survived. qwen LRX had goals M12-M14 die on Spark chat stalls/timeouts; to be safe I PAUSED
  module embeddings (16k/85.8k done, resumable). emb_resume.sh (nohup) restarts `pl_emb.py mod` after QWEN_DONE; run_all.sh (still waiting)
  then runs LRXP on old failed goals, then LR/LRP on P/Q once embeddings finish.
- Retrieval eval (eval_search.py, BM25 vs hybrid w/ partial embeddings): used PaperLib lemma in top-8 for 7/18 (bm25) vs 8/18 (hybrid);
  ~5 s per PaperLib search. 12,946 long theorem statements appear verbatim under >1 name in PaperLib (rough duplicate count).
- RESUME if everything died: `nohup ./emb_resume.sh &` and `nohup ./run_all.sh > logs/run_all.log 2>&1 &` in paperlib/.
- 11:04 PT: waiting for qwen LRX to finish (no PaperLib runs yet)
- 11:29 PT: run_all.sh + emb_resume.sh alive; qwen LRX at 22/26 (R5,X1-3 left, then L reruns, then QWEN_DONE). Several LRX goals had 0 compiles (Spark chat stalls) - autoagent reruns them later.
- 11:56 PT: waiting; qwen LRX nearly done
- 12:09 PT: QWEN_DONE seen 11:59; run_all started LRXP on old failed goals; emb 'mod' resumed; autoagent also running nemotron L + qwen LRX redo X1-3 (4 concurrent streams on Spark => slow).
- 12:20 PT: alive. LRXP 4/22 done (M01/M02 0 compiles: Spark stalls under 4 concurrent streams = nemotron L + qwen X-redo + mine + emb). Contention clearly slows runs (~10 min/goal pair-wise); embeddings ~13 min/chunk (16 more chunks). Plan: interim report when LRXP finishes (~2h), rest keeps running.
- 12:46 PT alive, monitoring
- 12:59 PT alive; LRXP 10/22
- 13:10 PT alive; LRXP 12/21 (list: M01 M02 M04 M06 M07 M10-M16 M18 M20 R2-R5 X1-X3). Goedel runs by another worker; PaperLib stays on qwen. Interim report when LRXP finishes.
- 13:49 LRXP 16/21
- 14:05 PT: LRXP pass 1 ended with 17/21 json (R2 R4 X1 X2 CRASHED on embed_query timeouts; 10 of 17 had an llm_error (Spark stalls), several 0-compile). 2/17 solved (M11, M15), 0 PaperLib imports used.
  Patched agent_pl.py: embed_query retries + BM25-only fallback. Started pass 2 (nohup, logs/run_LRXP2.log): reruns missing + goals with llm_error&0 compiles. run_all.sh still alive: it waits for embedding 'done' then runs LR/LRP on P/Q.
- 14:10 PT: killed run_all.sh (embedding wait would take ~3h more: 10/21 module-emb chunks, 17 min/chunk under Spark contention). Started run_pq.sh (nohup): LR and LRP on 18 P/Q goals concurrently,
  PL_NO_MODEMB=1 (no module-level semantic search; BM25 + megatheorem embeddings). emb_resume.sh/pl_emb continue in background. RESUME: `nohup ./run_pq.sh > logs/run_pq.log 2>&1 &` (skips finished goals).
  LRXP pass 2 (old failed goals) also running -> 4 Spark streams from this work + others.
- 14:14 PT monitoring: LR/LRP json 2/36, LRXP 17/21
- 14:27 PT: P/Q runs ~10 min/goal; model time budget (10 min wall) is eaten by ~25 tok/s generation under contention (6144-token thinking turns take ~4 min): 0-compile results are budget/contention artefacts, same as old runs. Consider rerun w/ token-based budget if contention drops. LR/LRP P01,P02 unsolved.
- 14:52 PT alive: P/Q LR+LRP json 8/36, LRXP2 20/21 json, emb running
- 15:12 PT: P/Q 13/36
- 15:22 PT: P/Q 15/36; LRP solved P08 so far
- 15:42 PT: LRXP pass2 done (21/21 json); P/Q 19/36 json; emb chunk 13/21
- 16:02 PT: P/Q 23/36
- 16:16 PT: P/Q 26/36
- 16:32 PT: P/Q 29/36. LRXP pass2 final: 2/21 solved (M11,M15), 0 PaperLib imports, many llm errors. LRP so far: P08,P14 solved, Q01 solved-with-axioms; LR 0.
- 17:10 PT: ALL_DONE; README.md + results.csv written. Final report sent. Embeddings (mod) still running in background.
