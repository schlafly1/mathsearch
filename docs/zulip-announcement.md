# Zulip announcement draft (not posted)

Draft text kept for reference. The Lean community guidelines do not allow
AI-written comments on Zulip or GitHub, so any actual post must be rewritten
in the poster's own words.

Suggested channel: Machine Learning for Theorem Proving.
Suggested topic: "verdict: is this theorem already proved in Lean?"

---

I've put together a small open-source tool, **verdict**, that takes an informal math claim and checks whether it's already formally proved in Lean: [github.com/schlafly1/mathsearch](https://github.com/schlafly1/mathsearch)

It searches Google DeepMind's PaperLib (formal-papers), Mathlib, and the formal-papers-2024/2025/2026 paper repos, about 8 million declarations in all. It then reports one of four answers:
- **PROVED**: a matching declaration whose `#print axioms` shows only the standard axioms.
- **CONDITIONAL**: a match that depends on an unproved PaperLib `@[megatheorem]`.
- **FALSE**: the negation is proved.
- **UNKNOWN**: nothing faithful found, which means not found rather than unproved.

Each answer links to the declaration at a pinned commit.

There are also modes for fast ranked lookup (`--lookup`, a few seconds, with no LLM needed), for checking whether an arXiv paper has been formalized (`--paper`), and for an experimental claim-to-Lean translation with a proof attempt (`--formalize`). Matching uses keyword plus embedding search, and a local LLM served by Ollama does the judging. Prebuilt indexes are on [Hugging Face](https://huggingface.co/datasets/schlafly/verdict-indexes), so setup takes minutes rather than hours.

It's a prototype. On a 27-claim test, lookup puts the right theorem in its top 10 for 17 of them. The full verdict was correct on 24 of 26 test claims. Translating claims into Lean still often fails on harder statements. Feedback, bug reports and test claims it gets wrong are very welcome.
