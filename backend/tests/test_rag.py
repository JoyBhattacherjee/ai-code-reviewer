from __future__ import annotations

from app.rag.bm25 import BM25Index
from app.rag.chunker import chunk_file
from app.rag.retriever import HybridRetriever, reciprocal_rank_fusion
from app.rag.text_utils import tokenize
from app.rag.vector_store import InMemoryVectorStore
from tests.conftest import REPO_FILES

PY_SOURCE = '''import os

CONST = 1


@decorator
def foo(a):
    return a


class Bar:
    def one(self):
        return 1

    def two(self):
        return 2
'''


def test_tokenize_splits_identifiers():
    toks = tokenize("getUserName snake_case_name")
    assert {"getusername", "get", "user", "name", "snake_case_name", "snake", "case"} <= set(toks)


def test_python_chunks_follow_symbols_and_line_ranges():
    chunks = chunk_file("o/r", "m.py", PY_SOURCE)
    by_symbol = {c.symbol: c for c in chunks}
    assert {"foo", "Bar", "<module>"} <= set(by_symbol)
    lines = PY_SOURCE.splitlines()
    for c in chunks:  # every chunk's content must match its claimed line range exactly
        assert c.content == "\n".join(lines[c.start_line - 1 : c.end_line])
    assert by_symbol["foo"].content.startswith("@decorator")  # decorators included


def test_large_class_is_split_by_method_and_fallbacks_work():
    methods = {c.symbol for c in chunk_file("o/r", "m.py", PY_SOURCE, max_lines=5)}
    assert {"Bar.one", "Bar.two"} <= methods
    broken = chunk_file("o/r", "broken.py", "def (:\n" * 100)
    assert broken and all(c.symbol is None for c in broken)  # syntax error -> line windows
    js = chunk_file("o/r", "a.js", "\n".join(f"const v{i} = {i};" for i in range(150)))
    assert len(js) >= 3 and js[0].language == "javascript"
    assert chunk_file("o/r", "empty.py", "  \n") == []


def test_bm25_ranks_exact_terms_first():
    docs = [tokenize(t) for t in ["open the door", "make_token for user", "close window"]]
    assert BM25Index(docs).top(tokenize("make_token"), 3)[0][0] == 1


def test_rrf_rewards_agreement():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "c", "d"]])
    assert max(fused, key=fused.get) == "b"


def test_hybrid_retriever_finds_relevant_chunks():
    store = InMemoryVectorStore()
    for path, src in REPO_FILES.items():
        store.upsert(chunk_file("acme/app", path, src))
    retriever = HybridRetriever(store)

    # (the in-memory store is lexical only; Chroma adds true semantic matching in production)
    top = retriever.search("acme/app", "verify password against stored hash", k=3)
    assert top[0].chunk.symbol == "verify_password"

    exact = retriever.search("acme/app", "make_token", k=2)
    assert exact[0].chunk.symbol == "make_token" and "bm25" in exact[0].via
    assert retriever.search("acme/app", "   ") == [] and retriever.search("other/repo", "make_token") == []
