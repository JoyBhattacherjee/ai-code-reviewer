"""SQLite persistence for reviews and finding feedback."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from app.errors import NotFoundError
from app.schemas import Review, ReviewStatus, ReviewSummary, Stats, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_created ON reviews(created_at DESC);
CREATE TABLE IF NOT EXISTS feedback (
    review_id TEXT NOT NULL,
    finding_idx INTEGER NOT NULL,
    vote TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (review_id, finding_idx)
);
"""


class ReviewRepository:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._path = str(db_path)
        self._lock = threading.RLock()
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # -- CRUD ------------------------------------------------------------------
    def save(self, review: Review) -> None:
        summary = ReviewSummary.from_review(review).model_dump_json()
        with self._lock, self._conn() as c:
            c.execute(
                """INSERT INTO reviews (id, created_at, status, summary_json, data)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     status=excluded.status, summary_json=excluded.summary_json, data=excluded.data""",
                (review.id, review.created_at.isoformat(), review.status.value, summary, review.model_dump_json()),
            )

    def get(self, review_id: str) -> Review | None:
        with self._conn() as c:
            row = c.execute("SELECT data FROM reviews WHERE id = ?", (review_id,)).fetchone()
        return Review.model_validate_json(row["data"]) if row else None

    def require(self, review_id: str) -> Review:
        review = self.get(review_id)
        if review is None:
            raise NotFoundError(f"Review '{review_id}' not found.")
        return review

    def list(self, limit: int = 100) -> list[ReviewSummary]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT summary_json FROM reviews ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [ReviewSummary.model_validate_json(r["summary_json"]) for r in rows]

    def delete(self, review_id: str) -> bool:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM feedback WHERE review_id = ?", (review_id,))
            cur = c.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
            return cur.rowcount > 0

    # -- feedback ----------------------------------------------------------------
    def set_feedback(self, review_id: str, finding_idx: int, vote: Literal["up", "down"] | None) -> Review:
        with self._lock:
            review = self.require(review_id)
            if not 0 <= finding_idx < len(review.findings):
                raise NotFoundError("Finding not found.")
            review.findings[finding_idx].feedback = vote
            self.save(review)
            with self._conn() as c:
                if vote is None:
                    c.execute(
                        "DELETE FROM feedback WHERE review_id = ? AND finding_idx = ?", (review_id, finding_idx)
                    )
                else:
                    c.execute(
                        "INSERT OR REPLACE INTO feedback VALUES (?, ?, ?, ?)",
                        (review_id, finding_idx, vote, utcnow().isoformat()),
                    )
            return review

    # -- housekeeping ---------------------------------------------------------------
    def fail_incomplete(self) -> int:
        """Mark reviews left queued/running by a previous process as failed."""
        count = 0
        for row in self._select_ids((ReviewStatus.QUEUED, ReviewStatus.RUNNING)):
            review = self.get(row)
            if review:
                review.status = ReviewStatus.FAILED
                review.error = "Interrupted by a server restart."
                review.finished_at = utcnow()
                self.save(review)
                count += 1
        return count

    def _select_ids(self, statuses: tuple[ReviewStatus, ...]) -> list[str]:
        marks = ",".join("?" for _ in statuses)
        with self._conn() as c:
            rows = c.execute(f"SELECT id FROM reviews WHERE status IN ({marks})", [s.value for s in statuses])
            return [r["id"] for r in rows.fetchall()]

    def stats(self) -> Stats:
        stats = Stats(findings_by_severity={})
        with self._conn() as c:
            for row in c.execute("SELECT summary_json FROM reviews").fetchall():
                s = ReviewSummary.model_validate_json(row["summary_json"])
                stats.total_reviews += 1
                if s.status == ReviewStatus.COMPLETED:
                    stats.completed_reviews += 1
                for sev, n in s.finding_counts.items():
                    stats.findings_by_severity[sev] = stats.findings_by_severity.get(sev, 0) + n
                    stats.total_findings += n
            for row in c.execute("SELECT vote, COUNT(*) AS n FROM feedback GROUP BY vote").fetchall():
                if row["vote"] == "up":
                    stats.helpful_votes = row["n"]
                else:
                    stats.unhelpful_votes = row["n"]
        return stats
