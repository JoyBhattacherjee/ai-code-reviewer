from __future__ import annotations

import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.api.deps import get_container
from app.container import Container
from app.errors import AppError, ConfigError
from app.integrations.github_client import verify_signature
from app.schemas import ReviewRequest

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])

REVIEW_ACTIONS = {"opened", "synchronize", "reopened", "ready_for_review"}


@router.post("/github", status_code=202)
async def github_webhook(
    request: Request, background: BackgroundTasks, c: Container = Depends(get_container)
) -> dict:
    """Receives GitHub `pull_request` events, reviews the PR and posts the result back."""
    secret = c.settings.github_webhook_secret
    if not secret:
        raise ConfigError("GITHUB_WEBHOOK_SECRET is not configured.")

    body = await request.body()
    if not verify_signature(secret, body, request.headers.get("X-Hub-Signature-256")):
        raise AppError("Invalid webhook signature.", status_code=401, code="bad_signature")

    event = request.headers.get("X-GitHub-Event", "")
    if event == "ping":
        return {"status": "pong"}
    if event != "pull_request":
        return {"status": "ignored", "reason": f"event '{event}' not handled"}

    payload = json.loads(body)
    pr = payload.get("pull_request") or {}
    if payload.get("action") not in REVIEW_ACTIONS or pr.get("draft"):
        return {"status": "ignored", "reason": "action not reviewable"}

    c.require_anthropic()
    req = ReviewRequest(pr_url=pr["html_url"], use_rag=c.indexer.is_ready(payload["repository"]["full_name"]), post_to_github=True)
    review = c.service.create(req)
    background.add_task(c.service.execute, review.id, req)
    log.info("Webhook queued review %s for %s", review.id, pr["html_url"])
    return {"status": "queued", "review_id": review.id}
