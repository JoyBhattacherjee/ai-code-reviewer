from __future__ import annotations

import hashlib
import hmac
import json

from app.schemas import ReviewStatus
from tests.conftest import REPO_FILES, SAMPLE_DIFF, good_submission, text, tool_use


def _index_repo(container) -> None:
    for path, src in REPO_FILES.items():
        from app.rag.chunker import chunk_file

        container.store.upsert(chunk_file("acme/app", path, src))
        target = container.settings.repos_dir / "acme__app" / "files" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(src)
    container.indexer.mark_indexing("acme/app", None)
    from app.schemas import RepoMeta

    container.indexer._write_meta(RepoMeta(repo="acme/app", status="ready", files=2, chunks=5))


def test_health_and_missing_api_key(make_client):
    client, _, _ = make_client(None)
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["anthropic_configured"] is False
    r = client.post("/api/reviews", json={"diff": SAMPLE_DIFF})
    assert r.status_code == 503 and r.json()["error"]["code"] == "not_configured"


def test_request_validation(make_client):
    client, _, _ = make_client([])
    assert client.post("/api/reviews", json={}).status_code == 422
    both = {"diff": SAMPLE_DIFF, "pr_url": "https://github.com/a/b/pull/1"}
    assert client.post("/api/reviews", json=both).status_code == 422
    assert client.post("/api/reviews", json={"diff": SAMPLE_DIFF, "post_to_github": True}).status_code == 422


def test_full_review_with_rag_tool_loop(make_client):
    script = [
        [text("Let me check how tokens are made."), tool_use("search_codebase", {"query": "make_token"}, "t1")],
        [tool_use("read_file", {"path": "app/auth.py", "start_line": 1, "end_line": 5}, "t2")],
        [tool_use("submit_review", good_submission(), "t3")],
    ]
    client, container, fake = make_client(script)
    _index_repo(container)

    created = client.post("/api/reviews", json={"diff": SAMPLE_DIFF, "repo": "acme/app", "title": "Auth change"})
    assert created.status_code == 202
    review = client.get(f"/api/reviews/{created.json()['id']}").json()

    assert review["status"] == ReviewStatus.COMPLETED.value and review["verdict"] == "request_changes"
    assert review["rag_enabled"] is True and review["rag_chunks_used"] >= 1
    # low-confidence, off-diff and duplicate findings are filtered; far-away line becomes file-level
    titles = [(f["title"], f["line"]) for f in review["findings"]]
    assert titles == [("Plaintext password comparison", 11), ("No tests added", None)]
    assert review["usage"]["input_tokens"] == 300
    kinds = [e["kind"] for e in review["events"]]
    assert "tool_call" in kinds and "thinking" in kinds

    first, last = fake.calls[0], fake.calls[-1]
    assert {t["name"] for t in first["tools"]} == {"search_codebase", "read_file", "submit_review"}
    assert "tool_choice" not in first and first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "related_code" in first["messages"][0]["content"] and "   11 |+" in first["messages"][0]["content"]
    assert last["messages"][-1]["content"][0]["tool_use_id"] == "t3"

    # feedback + stats + list + delete
    rid = review["id"]
    assert client.put(f"/api/reviews/{rid}/findings/0/feedback", json={"vote": "up"}).json()["findings"][0]["feedback"] == "up"
    assert client.put(f"/api/reviews/{rid}/findings/9/feedback", json={"vote": "up"}).status_code == 404
    stats = client.get("/api/stats").json()
    assert stats["helpful_votes"] == 1 and stats["total_findings"] == 2
    assert [r["id"] for r in client.get("/api/reviews").json()] == [rid]
    assert client.delete(f"/api/reviews/{rid}").status_code == 204
    assert client.get(f"/api/reviews/{rid}").status_code == 404


def test_without_index_forces_submit_and_retries_invalid_payload(make_client):
    bad = {"summary": "x", "verdict": "approve", "findings": [{"file": "a", "severity": "banana"}]}
    script = [
        [tool_use("submit_review", bad, "t1")],
        [tool_use("submit_review", {"summary": "Looks fine.", "verdict": "approve", "findings": []}, "t2")],
    ]
    client, _, fake = make_client(script)
    rid = client.post("/api/reviews", json={"diff": SAMPLE_DIFF, "repo": "acme/app"}).json()["id"]
    review = client.get(f"/api/reviews/{rid}").json()

    assert review["status"] == "completed" and review["verdict"] == "approve" and review["findings"] == []
    assert review["rag_enabled"] is False
    assert all(c["tool_choice"] == {"type": "tool", "name": "submit_review"} for c in fake.calls)
    assert [t["name"] for t in fake.calls[0]["tools"]] == ["submit_review"]
    retry_result = fake.calls[-1]["messages"][2]["content"][0]
    assert retry_result["is_error"] is True and "Invalid review payload" in retry_result["content"]
    assert any(e["kind"] == "warning" for e in review["events"])


def test_agent_gives_up_and_review_is_marked_failed(make_client):
    client, container, _ = make_client([[text("no tool call")]] * 10)
    rid = client.post("/api/reviews", json={"diff": SAMPLE_DIFF}).json()["id"]
    review = client.get(f"/api/reviews/{rid}").json()
    assert review["status"] == "failed" and "step budget" in review["error"]
    assert review["finished_at"] is not None


def test_empty_diff_fails_cleanly_and_incomplete_reviews_recover(make_client):
    client, container, _ = make_client([])
    rid = client.post("/api/reviews", json={"diff": "not a diff"}).json()["id"]
    assert client.get(f"/api/reviews/{rid}").json()["status"] == "failed"

    stuck = container.service.create(__import__("app.schemas", fromlist=["ReviewRequest"]).ReviewRequest(diff=SAMPLE_DIFF))
    assert container.reviews.fail_incomplete() == 1
    assert container.reviews.require(stuck.id).error == "Interrupted by a server restart."


def test_webhook_signature_and_routing(make_client, settings):
    client, _, _ = make_client([])

    def post(event: str, payload: dict, secret: str = settings.github_webhook_secret):
        body = json.dumps(payload).encode()
        sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return client.post(
            "/api/webhooks/github", content=body,
            headers={"X-GitHub-Event": event, "X-Hub-Signature-256": sig, "Content-Type": "application/json"},
        )

    assert post("ping", {}).json() == {"status": "pong"}
    assert post("ping", {}, secret="wrong").status_code == 401
    assert post("issues", {}).json()["status"] == "ignored"
    draft = {"action": "opened", "pull_request": {"draft": True, "html_url": "x"}, "repository": {"full_name": "a/b"}}
    assert post("pull_request", draft).json()["status"] == "ignored"
