# mathsearch — prototype search over theorems & proofs

> **Experiment / prototype.** Small sample corpus, hand-written parsers, noisy LLM glosses; expect rough edges. Private repo for now.

Keyword (SQLite FTS5/bm25) + semantic (embeddings) + hybrid (reciprocal-rank fusion) search over a small sample corpus:

| source | what | items |
|---|---|---|
| `mathlib` | declarations (name, statement, docstring, GitHub + mathlib4_docs links) from 44 Mathlib files, pinned commit | ~1530 |
| `arxiv` | abstracts, math.NT/CO/MG/AG/PR/FA/DS, via arXiv OAI-PMH | 240 |
| `own-sphere-packing` | R Schlafly's write-ups (markdown chunks) + Lean theorems from `schlafly1/sphere-packing` (read-only) | ~290 |

## Run
```sh
./tunnel.sh                 # SSH tunnel localhost:11435 -> Ollama (nomic-embed-text) on 'spark' (nothing installed remotely)
python3 fetch_data.py       # one-off; idempotent; needs `gh` login for the own-repo part
python3 gloss.py            # optional (≈8 min): LLM one-line glosses for Lean items with no docstring
python3 ingest.py           # builds mathsearch.db (FTS5 + embeddings). Only numpy is required.
python3 search.py "Wilson's theorem" --mode hybrid -k 8      # keyword | semantic | hybrid ; --source mathlib|arxiv|own-sphere-packing ; --json
python3 eval.py -v          # 32-query hand-made relevance check (hit@5 / MRR)
```
Switch embedder: `MATHSEARCH_EMBED=ollama|lsa python3 ingest.py` (or `--embed`). `OLLAMA_URL`, `OLLAMA_MODEL` select the endpoint/model
(`OLLAMA_URL=http://spark-2251:11434` if you run on a machine that is on the tailnet). `lsa` = numpy-only TF-IDF+SVD fallback, no network.
The query embedder is chosen from the DB's metadata, so search always matches how the index was built.
Re-ingest caches embeddings by text hash, so only changed items are re-embedded.

## Files
`corpus.py` (Lean/markdown/arXiv parsers) · `embed.py` · `ingest.py` · `search.py` · `gloss.py` · `eval.py` · `examples.txt` (real output).

## Embeddings: how they are produced
`embed.py` calls Ollama `/api/embed` with model `nomic-embed-text` (768-d). `tunnel.sh` forwards `localhost:11435` to port 11434 of Ollama on the host `spark` (an alias in your own `~/.ssh/config`, jumping through `cyber1`). Verify: `curl -s localhost:11435/api/tags | grep nomic-embed-text`.

## autoagent

Compile-loop Lean proof agent (arms L / LR / LRX) with keyword and embedding lemma search and cross-repo import. Results for qwen3.6:35b and Goedel-Prover-V2 32B on 26 bake-off goals are in [`autoagent/`](autoagent/).

## autoagent/paperlib

The same agent with retrieval and import from DeepMind's PaperLib (`formal-papers`): 4.75M declarations, unproved megatheorems flagged. Index-building scripts, eval goals, and results are in [`autoagent/paperlib/`](autoagent/paperlib/).

## verdict

Prototype that, given an informal claim, returns **PROVED / CONDITIONAL / FALSE / UNKNOWN** with a Lean statement, source link, axioms (`#print axioms`), and a match-confidence note. It searches PaperLib and Mathlib (and other indexed repos). Setup, index-build commands, and test results are in [`verdict/`](verdict/).


