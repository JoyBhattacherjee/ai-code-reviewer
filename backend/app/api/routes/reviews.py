from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Response

from app.api.deps import get_container
from app.container import Container
from app.errors import NotFoundError
from app.schemas import FeedbackRequest, Review, ReviewRequest, ReviewSummary

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


@router.post("", response_model=Review, status_code=202)
def create_review(
    req: ReviewRequest, background: BackgroundTasks, c: Container = Depends(get_container)
) -> Review:
    """Queue a review. Poll ``GET /api/reviews/{id}`` for progress."""
    c.require_anthropic()
    review = c.service.create(req)
    background.add_task(c.service.execute, review.id, req)
    return review


@router.get("", response_model=list[ReviewSummary])
def list_reviews(limit: int = 100, c: Container = Depends(get_container)) -> list[ReviewSummary]:
    return c.reviews.list(limit=max(1, min(limit, 500)))


@router.get("/{review_id}", response_model=Review)
def get_review(review_id: str, c: Container = Depends(get_container)) -> Review:
    return c.reviews.require(review_id)


@router.delete("/{review_id}", status_code=204)
def delete_review(review_id: str, c: Container = Depends(get_container)) -> Response:
    if not c.reviews.delete(review_id):
        raise NotFoundError(f"Review '{review_id}' not found.")
    return Response(status_code=204)


@router.put("/{review_id}/findings/{index}/feedback", response_model=Review)
def set_feedback(
    review_id: str, index: int, body: FeedbackRequest, c: Container = Depends(get_container)
) -> Review:
    return c.reviews.set_feedback(review_id, index, body.vote)
