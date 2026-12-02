"""Embedding providers.
  ollama : nomic-embed-text via an Ollama endpoint (default http://localhost:11435 = SSH tunnel to spark's Ollama)
  lsa    : numpy-only TF-IDF + truncated SVD fallback (no network, no install)
Select with MATHSEARCH_EMBED=ollama|lsa  and  OLLAMA_URL / OLLAMA_MODEL.
"""
import json, os, re, urllib.request
import numpy as np

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11435")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "nomic-embed-text")


def _norm(m):
    m = np.asarray(m, dtype=np.float32)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)


class OllamaEmbedder:
    name = f"ollama:{OLLAMA_MODEL}"
    def __init__(self, url=OLLAMA_URL, model=OLLAMA_MODEL):
        self.url, self.model = url.rstrip("/"), model
    def _post(self, texts):
        req = urllib.request.Request(self.url + "/api/embed", method="POST",
                                     data=json.dumps({"model": self.model, "input": texts, "truncate": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=300))["embeddings"]
    def embed_docs(self, texts, batch=16, progress=None):
        out = []
        for i in range(0, len(texts), batch):
            out += self._post(["search_document: " + t for t in texts[i:i + batch]])
            if progress: progress(min(i + batch, len(texts)), len(texts))
        return _norm(out)
    def embed_queries(self, texts):
        return _norm(self._post(["search_query: " + t for t in texts]))


class LSAEmbedder:
    """TF-IDF -> truncated SVD. Fitted on the corpus at ingest time; params stored in data/lsa.npz."""
    name = "lsa-tfidf-svd"
    PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "lsa.npz")
    def __init__(self, dim=256):
        self.dim, self.vocab, self.idf, self.proj = dim, None, None, None
        if os.path.exists(self.PATH):
            z = np.load(self.PATH, allow_pickle=True)
            self.vocab = {w: i for i, w in enumerate(z["vocab"])}; self.idf = z["idf"]; self.proj = z["proj"]
    @staticmethod
    def tok(t):
        return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 1]
    def _tfidf(self, texts):
        X = np.zeros((len(texts), len(self.vocab)), dtype=np.float32)
        for r, t in enumerate(texts):
            for w in self.tok(t):
                j = self.vocab.get(w)
                if j is not None: X[r, j] += 1
        X = np.log1p(X) * self.idf
        return _norm(X)
    def embed_docs(self, texts, progress=None):
        if self.proj is None:
            from collections import Counter
            df = Counter(w for t in texts for w in set(self.tok(t)))
            words = sorted(w for w, c in df.items() if c >= 2)
            self.vocab = {w: i for i, w in enumerate(words)}
            self.idf = np.array([np.log(len(texts) / df[w]) + 1 for w in words], dtype=np.float32)
            X = self._tfidf(texts)
            _, _, vt = np.linalg.svd(X, full_matrices=False)
            self.proj = vt[:self.dim].T.astype(np.float32)
            np.savez(self.PATH, vocab=np.array(words), idf=self.idf, proj=self.proj)
        return _norm(self._tfidf(texts) @ self.proj)
    def embed_queries(self, texts):
        return _norm(self._tfidf(texts) @ self.proj)


def get_embedder(kind=None):
    kind = kind or os.environ.get("MATHSEARCH_EMBED", "ollama")
    return {"ollama": OllamaEmbedder, "lsa": LSAEmbedder}[kind]()
