"""Hybrid retrieval: dense (vector) + sparse (BM25) fused with Reciprocal Rank Fusion."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from app.rag.bm25 import BM25Index
from app.rag.chunker import CodeChunk
from app.rag.text_utils import tokenize
from app.rag.vector_store import VectorStore


@dataclass(frozen=True)
class Retrieved:
    chunk: CodeChunk
    score: float
    via: tuple[str, ...]


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """score(d) = sum over rankings of 1 / (k + rank). Robust to incomparable score scales."""
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (k + rank)
    return fused


class HybridRetriever:
    def __init__(self, store: VectorStore, rrf_k: int = 60) -> None:
        self._store = store
        self._rrf_k = rrf_k
        self._lock = threading.RLock()
        self._bm25: dict[str, tuple[int, BM25Index, list[CodeChunk]]] = {}

    def invalidate(self, repo: str) -> None:
        with self._lock:
            self._bm25.pop(repo, None)

    def _sparse_index(self, repo: str) -> tuple[BM25Index, list[CodeChunk]] | None:
        with self._lock:
            cached = self._bm25.get(repo)
            current = self._store.count(repo)
            if cached and cached[0] == current:
                return cached[1], cached[2]
            chunks = self._store.all_chunks(repo)
            if not chunks:
                return None
            index = BM25Index([tokenize(c.embedding_text) for c in chunks])
            self._bm25[repo] = (current, index, chunks)
            return index, chunks

    def search(self, repo: str, query: str, k: int = 6) -> list[Retrieved]:
        if not query.strip():
            return []
        pool = max(k * 3, 10)
        by_id: dict[str, CodeChunk] = {}
        via: dict[str, set[str]] = {}

        dense = self._store.query(repo, query, pool)
        for s in dense:
            by_id[s.chunk.id] = s.chunk
            via.setdefault(s.chunk.id, set()).add("dense")

        sparse_ids: list[str] = []
        sparse = self._sparse_index(repo)
        if sparse:
            index, chunks = sparse
            for idx, _score in index.top(tokenize(query), pool):
                c = chunks[idx]
                by_id[c.id] = c
                via.setdefault(c.id, set()).add("bm25")
                sparse_ids.append(c.id)

        fused = reciprocal_rank_fusion([[s.chunk.id for s in dense], sparse_ids], self._rrf_k)
        ranked = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:k]
        return [Retrieved(by_id[cid], score, tuple(sorted(via[cid]))) for cid, score in ranked]
