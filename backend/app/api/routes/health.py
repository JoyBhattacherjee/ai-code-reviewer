from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.container import Container
from app.schemas import Stats

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
def health(c: Container = Depends(get_container)) -> dict:
    s = c.settings
    return {
        "status": "ok",
        "version": s.app_version,
        "model": s.claude_model,
        "vector_backend": s.vector_backend,
        "anthropic_configured": c.anthropic_client is not None,
        "github_token_configured": c.github.has_token,
        "webhook_configured": bool(s.github_webhook_secret),
    }


@router.get("/stats", response_model=Stats)
def stats(c: Container = Depends(get_container)) -> Stats:
    return c.reviews.stats()
