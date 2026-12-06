"""Exercises ChromaVectorStore against a real (local) Chroma using a deterministic fake embedder,
so no model download is needed. Skipped when chromadb isn't installed."""

from __future__ import annotations

import hashlib

import pytest

chromadb = pytest.importorskip("chromadb")

from app.rag.chunker import chunk_file  # noqa: E402
from app.rag.retriever import HybridRetriever  # noqa: E402
from app.rag.text_utils import tokenize  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from tests.conftest import REPO_FILES  # noqa: E402

DIM = 64


class HashEmbedding(chromadb.EmbeddingFunction):
    """Hashed bag-of-words embedder (deterministic, offline)."""

    def __init__(self) -> None:
        pass

    def __call__(self, input):  # noqa: A002 - Chroma's required signature
        out = []
        for doc in input:
            vec = [0.0] * DIM
            for tok in tokenize(doc):
                vec[int(hashlib.md5(tok.encode()).hexdigest(), 16) % DIM] += 1.0
            out.append(vec)
        return out

    @staticmethod
    def name() -> str:
        return "hash-embedding"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "HashEmbedding":
        return HashEmbedding()


def test_chroma_roundtrip_and_hybrid_search(tmp_path):
    store = ChromaVectorStore(tmp_path / "chroma", embedding_function=HashEmbedding())
    for path, src in REPO_FILES.items():
        store.upsert(chunk_file("acme/app", path, src))
    store.upsert(chunk_file("other/repo", "x.py", "def unrelated():\n    return 1\n"))

    assert store.count("acme/app") >= 4 and store.count("other/repo") == 1
    chunks = store.all_chunks("acme/app")
    assert {c.symbol for c in chunks} >= {"hash_password", "make_token", "verify_password", "DB"}
    assert all(c.content and not c.content.startswith("#") for c in chunks if c.language == "python" and c.symbol)

    hits = store.query("acme/app", "verify password hash", 3)
    assert hits and all(h.chunk.repo == "acme/app" for h in hits)

    top = HybridRetriever(store).search("acme/app", "make_token", k=2)
    assert top[0].chunk.symbol == "make_token"

    store.delete_repo("acme/app")
    assert store.count("acme/app") == 0 and store.count("other/repo") == 1
