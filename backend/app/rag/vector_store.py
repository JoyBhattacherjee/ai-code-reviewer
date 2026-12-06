"""Vector store abstraction with a persistent Chroma backend and an in-memory fallback."""

from __future__ import annotations

import math
import threading
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.rag.chunker import CodeChunk
from app.rag.text_utils import tokenize


@dataclass(frozen=True)
class ScoredChunk:
    chunk: CodeChunk
    score: float


class VectorStore(Protocol):
    def upsert(self, chunks: Sequence[CodeChunk]) -> None: ...
    def delete_repo(self, repo: str) -> None: ...
    def query(self, repo: str, text: str, k: int) -> list[ScoredChunk]: ...
    def all_chunks(self, repo: str) -> list[CodeChunk]: ...
    def count(self, repo: str) -> int: ...


# --------------------------------------------------------------------------- #
class InMemoryVectorStore:
    """Bag-of-words cosine similarity. Used for tests and `VECTOR_BACKEND=memory`."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._chunks: dict[str, dict[str, CodeChunk]] = {}
        self._vectors: dict[str, Counter[str]] = {}

    @staticmethod
    def _vec(text: str) -> Counter[str]:
        return Counter({t: 1 + math.log(c) for t, c in Counter(tokenize(text)).items()})

    @staticmethod
    def _norm(v: Counter[str]) -> float:
        return math.sqrt(sum(x * x for x in v.values())) or 1.0

    def upsert(self, chunks: Sequence[CodeChunk]) -> None:
        with self._lock:
            for c in chunks:
                self._chunks.setdefault(c.repo, {})[c.id] = c
                self._vectors[c.id] = self._vec(c.embedding_text)

    def delete_repo(self, repo: str) -> None:
        with self._lock:
            for cid in self._chunks.pop(repo, {}):
                self._vectors.pop(cid, None)

    def query(self, repo: str, text: str, k: int) -> list[ScoredChunk]:
        q = self._vec(text)
        qn = self._norm(q)
        with self._lock:
            scored = []
            for cid, chunk in self._chunks.get(repo, {}).items():
                v = self._vectors[cid]
                dot = sum(w * v.get(t, 0.0) for t, w in q.items())
                if dot > 0:
                    scored.append(ScoredChunk(chunk, dot / (qn * self._norm(v))))
        return sorted(scored, key=lambda s: s.score, reverse=True)[:k]

    def all_chunks(self, repo: str) -> list[CodeChunk]:
        with self._lock:
            return list(self._chunks.get(repo, {}).values())

    def count(self, repo: str) -> int:
        with self._lock:
            return len(self._chunks.get(repo, {}))


# --------------------------------------------------------------------------- #
class ChromaVectorStore:
    """Persistent store backed by ChromaDB (cosine space).

    By default Chroma embeds with its bundled ONNX MiniLM model (downloaded on first
    use). Pass ``embedding_function`` to plug in another model (e.g. Voyage / OpenAI).
    """

    COLLECTION = "code_chunks"

    def __init__(self, path: Path, embedding_function: Any | None = None) -> None:
        import chromadb  # imported lazily so tests / memory mode don't need it

        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path))
        kwargs: dict[str, Any] = {"name": self.COLLECTION, "metadata": {"hnsw:space": "cosine"}}
        if embedding_function is not None:
            kwargs["embedding_function"] = embedding_function
        self._col = self._client.get_or_create_collection(**kwargs)

    def upsert(self, chunks: Sequence[CodeChunk], batch_size: int = 100) -> None:
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            self._col.upsert(
                ids=[c.id for c in batch],
                documents=[c.embedding_text for c in batch],
                metadatas=[c.to_metadata() for c in batch],
            )

    def delete_repo(self, repo: str) -> None:
        self._col.delete(where={"repo": repo})

    def count(self, repo: str) -> int:
        return len(self._col.get(where={"repo": repo}, include=[])["ids"])

    def query(self, repo: str, text: str, k: int) -> list[ScoredChunk]:
        total = self.count(repo)
        if total == 0:
            return []
        res = self._col.query(
            query_texts=[text],
            n_results=min(k, total),
            where={"repo": repo},
            include=["documents", "metadatas", "distances"],
        )
        out: list[ScoredChunk] = []
        for cid, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0], strict=True
        ):
            out.append(ScoredChunk(CodeChunk.from_stored(cid, meta, doc), 1.0 - float(dist)))
        return out

    def all_chunks(self, repo: str) -> list[CodeChunk]:
        res = self._col.get(where={"repo": repo}, include=["documents", "metadatas"])
        return [
            CodeChunk.from_stored(cid, meta, doc)
            for cid, doc, meta in zip(res["ids"], res["documents"], res["metadatas"], strict=True)
        ]
