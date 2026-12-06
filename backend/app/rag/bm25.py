"""A small, dependency-free BM25 (Okapi) index used for the keyword half of hybrid search."""

from __future__ import annotations

import math
from collections import Counter, defaultdict


class BM25Index:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = len(docs)
        self.doc_len = [len(d) for d in docs]
        self.avgdl = (sum(self.doc_len) / self.n) if self.n else 1.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for idx, doc in enumerate(docs):
            for term, tf in Counter(doc).items():
                self.postings[term].append((idx, tf))
        self.idf = {
            term: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5))
            for term, p in self.postings.items()
        }

    def top(self, query_tokens: list[str], k: int) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(query_tokens):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for idx, tf in self.postings[term]:
                norm = self.k1 * (1 - self.b + self.b * self.doc_len[idx] / self.avgdl)
                scores[idx] += idf * (tf * (self.k1 + 1)) / (tf + norm)
        return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:k]
