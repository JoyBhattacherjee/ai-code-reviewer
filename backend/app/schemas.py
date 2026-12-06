"""Pydantic models shared by the API, the agent and storage."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


SEVERITY_ORDER = {s: i for i, s in enumerate(Severity)}


class Category(str, Enum):
    BUG = "bug"
    SECURITY = "security"
    PERFORMANCE = "performance"
    MAINTAINABILITY = "maintainability"
    STYLE = "style"
    TESTING = "testing"
    DOCS = "docs"


class Verdict(str, Enum):
    APPROVE = "approve"
    COMMENT = "comment"
    REQUEST_CHANGES = "request_changes"


class ReviewStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# --------------------------------------------------------------------------- #
# Diff
# --------------------------------------------------------------------------- #
class DiffLine(BaseModel):
    type: Literal["add", "del", "context"]
    old_no: int | None = None
    new_no: int | None = None
    content: str = ""


class DiffHunk(BaseModel):
    header: str
    old_start: int
    new_start: int
    lines: list[DiffLine] = Field(default_factory=list)


class DiffFile(BaseModel):
    path: str
    old_path: str | None = None
    status: Literal["added", "modified", "deleted", "renamed"] = "modified"
    binary: bool = False
    additions: int = 0
    deletions: int = 0
    hunks: list[DiffHunk] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Findings
# --------------------------------------------------------------------------- #
class Finding(BaseModel):
    file: str
    line: int | None = Field(default=None, description="Line number in the NEW version of the file")
    severity: Severity
    category: Category
    title: str
    body: str
    suggestion: str | None = None
    confidence: float = Field(default=0.7, ge=0, le=1)
    citations: list[str] = Field(default_factory=list)
    feedback: Literal["up", "down"] | None = None


class ReviewSubmission(BaseModel):
    """What the model submits through the `submit_review` tool."""

    summary: str
    verdict: Verdict
    findings: list[Finding] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Agent activity
# --------------------------------------------------------------------------- #
class AgentEvent(BaseModel):
    ts: datetime = Field(default_factory=utcnow)
    kind: Literal["info", "thinking", "tool_call", "tool_result", "warning", "error"] = "info"
    title: str
    detail: str | None = None


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0

    def add(self, usage: Any) -> None:
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cache_read_tokens += getattr(usage, "cache_read_input_tokens", 0) or 0
        self.cache_creation_tokens += getattr(usage, "cache_creation_input_tokens", 0) or 0


# --------------------------------------------------------------------------- #
# Reviews
# --------------------------------------------------------------------------- #
class Review(BaseModel):
    id: str = Field(default_factory=new_id)
    status: ReviewStatus = ReviewStatus.QUEUED
    source: Literal["github_pr", "diff"] = "diff"
    pr_url: str | None = None
    repo: str | None = None
    title: str = "Untitled review"
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    model: str | None = None
    rag_enabled: bool = False
    rag_chunks_used: int = 0
    summary: str | None = None
    verdict: Verdict | None = None
    findings: list[Finding] = Field(default_factory=list)
    files: list[DiffFile] = Field(default_factory=list)
    events: list[AgentEvent] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    error: str | None = None
    posted_to_github: bool = False

    def finding_counts(self) -> dict[str, int]:
        counts = {s.value: 0 for s in Severity}
        for f in self.findings:
            counts[f.severity.value] += 1
        return counts


class ReviewSummary(BaseModel):
    id: str
    status: ReviewStatus
    source: Literal["github_pr", "diff"]
    title: str
    repo: str | None
    pr_url: str | None
    verdict: Verdict | None
    created_at: datetime
    finished_at: datetime | None
    rag_enabled: bool
    files_changed: int
    finding_counts: dict[str, int]

    @classmethod
    def from_review(cls, r: Review) -> "ReviewSummary":
        return cls(
            id=r.id,
            status=r.status,
            source=r.source,
            title=r.title,
            repo=r.repo,
            pr_url=r.pr_url,
            verdict=r.verdict,
            created_at=r.created_at,
            finished_at=r.finished_at,
            rag_enabled=r.rag_enabled,
            files_changed=len(r.files),
            finding_counts=r.finding_counts(),
        )


class Stats(BaseModel):
    total_reviews: int = 0
    completed_reviews: int = 0
    total_findings: int = 0
    findings_by_severity: dict[str, int] = Field(default_factory=dict)
    helpful_votes: int = 0
    unhelpful_votes: int = 0


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #
class ReviewRequest(BaseModel):
    pr_url: str | None = None
    diff: str | None = None
    title: str | None = Field(default=None, max_length=200)
    repo: str | None = Field(default=None, pattern=r"^[\w.-]+/[\w.-]+$")
    use_rag: bool = True
    post_to_github: bool = False

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "ReviewRequest":
        has_pr = bool(self.pr_url and self.pr_url.strip())
        has_diff = bool(self.diff and self.diff.strip())
        if has_pr == has_diff:
            raise ValueError("Provide exactly one of 'pr_url' or 'diff'.")
        if self.post_to_github and not has_pr:
            raise ValueError("'post_to_github' requires 'pr_url'.")
        return self


class FeedbackRequest(BaseModel):
    vote: Literal["up", "down"] | None = None


class IndexRequest(BaseModel):
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$")
    ref: str | None = None


class RepoMeta(BaseModel):
    repo: str
    ref: str | None = None
    status: Literal["indexing", "ready", "failed"] = "indexing"
    files: int = 0
    chunks: int = 0
    indexed_at: datetime | None = None
    error: str | None = None
    local: bool = False
