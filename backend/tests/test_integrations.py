from __future__ import annotations

import hashlib
import hmac
import io
import json
import zipfile

import httpx
import pytest

from app.errors import AppError, GitHubError, NotFoundError
from app.integrations.github_client import GitHubClient, PullRef, parse_pr_url, verify_signature
from app.rag.indexer import RepoIndexer, is_indexable
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import InMemoryVectorStore
from tests.conftest import REPO_FILES


def test_parse_pr_url():
    ref = parse_pr_url("https://github.com/acme/app.js/pull/42/files")
    assert (ref.owner, ref.repo, ref.number, ref.full_name) == ("acme", "app.js", 42, "acme/app.js")
    with pytest.raises(AppError):
        parse_pr_url("https://example.com/nope")


def test_verify_signature():
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert verify_signature("k", body, good)
    assert not verify_signature("k", body, "sha256=deadbeef")
    assert not verify_signature("", body, good) and not verify_signature("k", body, None)


def _client(handler) -> GitHubClient:
    return GitHubClient("tok", transport=httpx.MockTransport(handler))


def test_github_client_errors_and_review_retry():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        if req.url.path.endswith("/pulls/1") and req.method == "GET":
            return httpx.Response(404)
        if req.url.path.endswith("/reviews"):
            has_comments = "comments" in json.loads(req.content)
            return httpx.Response(422 if has_comments else 200, json={})
        return httpx.Response(200, text="diff")

    gh = _client(handler)
    with pytest.raises(GitHubError) as err:
        gh.get_pull_request(PullRef("a", "b", 1))
    assert err.value.status_code == 404
    gh.post_review(PullRef("a", "b", 2), "sha", "body", [{"path": "x", "line": 1, "side": "RIGHT", "body": "c"}])
    posts = [c for c in calls if c[1].endswith("/reviews")]
    assert len(posts) == 2 and "comments" not in posts[1][2]  # retried without inline comments


def _zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, src in REPO_FILES.items():
            zf.writestr(f"acme-app-abc123/{path}", src)
        zf.writestr("acme-app-abc123/node_modules/x.js", "ignored()")
        zf.writestr("acme-app-abc123/logo.png", b"\x89PNG\x00\x00")
        zf.writestr("acme-app-abc123/../evil.py", "x = 1")  # zip-slip attempt
    return buf.getvalue()


def test_indexer_filters_guards_and_reads(settings):
    class FakeGH:
        def download_archive(self, repo, ref=None):
            return _zip_bytes()

    store = InMemoryVectorStore()
    indexer = RepoIndexer(settings, store, HybridRetriever(store), FakeGH())  # type: ignore[arg-type]
    meta = indexer.index_github("acme/app")
    assert meta.status == "ready" and meta.files == 2 and meta.chunks >= 4
    assert indexer.is_ready("acme/app") and [m.repo for m in indexer.list()] == ["acme/app"]
    assert not (settings.repos_dir / "evil.py").exists() and not (settings.repos_dir / "acme__app" / "evil.py").exists()

    text = indexer.read_file("acme/app", "app/db.py", 1, 2)
    assert "class DB" in text and "lines 1-2" in text
    with pytest.raises(NotFoundError):
        indexer.read_file("acme/app", "../meta.json")

    indexer.delete("acme/app")
    assert store.count("acme/app") == 0 and indexer.get("acme/app") is None


def test_indexer_records_failures(settings):
    class BoomGH:
        def download_archive(self, repo, ref=None):
            raise GitHubError("nope")

    store = InMemoryVectorStore()
    meta = RepoIndexer(settings, store, HybridRetriever(store), BoomGH()).index_github("acme/app")  # type: ignore[arg-type]
    assert meta.status == "failed" and meta.error == "nope"


def test_is_indexable():
    assert is_indexable("src/a.py", 100, 1000)
    assert not is_indexable("node_modules/a.js", 100, 1000)
    assert not is_indexable("src/a.py", 5000, 1000)
    assert not is_indexable("package-lock.json", 10, 1000) and not is_indexable("a.min.js", 10, 1000)
