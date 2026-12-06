"""Orchestrates a review: resolve input -> parse diff -> run agent -> persist -> (optionally) post to GitHub."""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agent.reviewer import ReviewAgent
from app.config import Settings
from app.errors import AppError
from app.integrations.github_client import GitHubClient, PullRef, parse_pr_url
from app.schemas import (
    AgentEvent,
    Finding,
    Review,
    ReviewRequest,
    ReviewStatus,
    Severity,
    Verdict,
    utcnow,
)
from app.services.diff_parser import parse_unified_diff, visible_new_lines
from app.storage.reviews import ReviewRepository

log = logging.getLogger(__name__)

SEVERITY_ICON = {
    Severity.CRITICAL: "🛑", Severity.HIGH: "🔴", Severity.MEDIUM: "🟠", Severity.LOW: "🟡", Severity.INFO: "🔵",
}


def format_comment(f: Finding) -> str:
    out = [f"{SEVERITY_ICON[f.severity]} **{f.severity.value.upper()} · {f.category.value}** — {f.title}", "", f.body]
    if f.suggestion:
        out += ["", "**Suggestion**", "", f.suggestion]
    return "\n".join(out)


class ReviewService:
    def __init__(
        self,
        settings: Settings,
        reviews: ReviewRepository,
        github: GitHubClient,
        agent_factory: Callable[[], ReviewAgent],
    ) -> None:
        self._s = settings
        self._reviews = reviews
        self._github = github
        self._agent_factory = agent_factory

    # ------------------------------------------------------------------ create
    def create(self, req: ReviewRequest) -> Review:
        if req.pr_url:
            ref = parse_pr_url(req.pr_url)
            review = Review(
                source="github_pr", pr_url=req.pr_url, repo=req.repo or ref.full_name,
                title=req.title or f"{ref.full_name}#{ref.number}",
            )
        else:
            review = Review(source="diff", repo=req.repo, title=req.title or "Pasted diff")
        review.rag_enabled = req.use_rag
        review.model = self._s.claude_model
        self._reviews.save(review)
        return review

    # ------------------------------------------------------------------ execute (blocking; runs in a worker thread)
    def execute(self, review_id: str, req: ReviewRequest) -> None:
        review = self._reviews.require(review_id)
        review.status = ReviewStatus.RUNNING
        self._reviews.save(review)

        def emit(event: AgentEvent) -> None:
            review.events.append(event)
            self._reviews.save(review)

        try:
            diff_text, description, pr, head_sha = self._resolve_input(req, review, emit)
            files = parse_unified_diff(diff_text)
            if not files:
                raise AppError("No file changes found in the supplied diff.", status_code=422)
            review.files = files
            emit(AgentEvent(
                kind="info",
                title=f"Parsed {len(files)} file(s): +{sum(f.additions for f in files)} −{sum(f.deletions for f in files)}",
            ))

            result = self._agent_factory().run(
                title=review.title, description=description, files=files,
                repo=review.repo, use_rag=req.use_rag, on_event=emit,
            )
            review.summary = result.summary
            review.verdict = result.verdict
            review.findings = result.findings
            review.usage = result.usage
            review.rag_enabled = result.rag_active
            review.rag_chunks_used = result.rag_chunks_used
            review.status = ReviewStatus.COMPLETED

            if req.post_to_github and pr and head_sha:
                self._post_to_github(review, pr, head_sha, emit)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user via review.error
            log.exception("Review %s failed", review_id)
            review.status = ReviewStatus.FAILED
            review.error = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
            review.events.append(AgentEvent(kind="error", title="Review failed", detail=review.error))
        finally:
            review.finished_at = utcnow()
            self._reviews.save(review)

    # ------------------------------------------------------------------ helpers
    def _resolve_input(
        self, req: ReviewRequest, review: Review, emit: Callable[[AgentEvent], None]
    ) -> tuple[str, str, PullRef | None, str | None]:
        if req.diff:
            return req.diff, "", None, None
        pr = parse_pr_url(req.pr_url or "")
        emit(AgentEvent(kind="info", title=f"Fetching {pr.full_name}#{pr.number} from GitHub"))
        meta = self._github.get_pull_request(pr)
        diff = self._github.get_pull_request_diff(pr)
        review.title = req.title or meta.get("title") or review.title
        return diff, meta.get("body") or "", pr, (meta.get("head") or {}).get("sha")

    def _post_to_github(self, review: Review, pr: PullRef, sha: str, emit: Callable[[AgentEvent], None]) -> None:
        by_path = {f.path: visible_new_lines(f) for f in review.files}
        inline, general = [], []
        for f in review.findings:
            if f.line is not None and f.line in by_path.get(f.file, set()):
                inline.append({"path": f.file, "line": f.line, "side": "RIGHT", "body": format_comment(f)})
            else:
                general.append(f"- **{f.file}** — {f.title}")
        counts = review.finding_counts()
        verdict = review.verdict.value.replace("_", " ") if review.verdict else "comment"
        body = [
            f"## 🤖 AI Code Review — {verdict}", "", review.summary or "",
            "", " · ".join(f"{n} {s}" for s, n in counts.items() if n) or "No findings.",
        ]
        if general:
            body += ["", "**Other notes**", *general]
        event = "REQUEST_CHANGES" if review.verdict == Verdict.REQUEST_CHANGES else "COMMENT"
        try:
            self._github.post_review(pr, sha, "\n".join(body), inline, event)
            review.posted_to_github = True
            emit(AgentEvent(kind="info", title=f"Posted review to GitHub ({len(inline)} inline comment(s))"))
        except AppError as exc:
            emit(AgentEvent(kind="warning", title="Could not post review to GitHub", detail=exc.message))
