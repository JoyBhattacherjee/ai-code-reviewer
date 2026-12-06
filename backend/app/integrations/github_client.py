"""Thin GitHub REST client (sync; called from worker threads)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.errors import AppError, GitHubError

log = logging.getLogger(__name__)

_PR_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")


@dataclass(frozen=True)
class PullRef:
    owner: str
    repo: str
    number: int

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


def parse_pr_url(url: str) -> PullRef:
    m = _PR_URL.search(url)
    if not m:
        raise AppError("Not a valid GitHub pull request URL.", status_code=422, code="bad_pr_url")
    return PullRef(m.group(1), m.group(2), int(m.group(3)))


def verify_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    """Validate GitHub's ``X-Hub-Signature-256`` header in constant time."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


class GitHubClient:
    API = "https://api.github.com"

    def __init__(self, token: str = "", timeout: float = 30.0, transport: httpx.BaseTransport | None = None):
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-code-reviewer",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.has_token = bool(token)
        self._http = httpx.Client(
            base_url=self.API, headers=headers, timeout=timeout, follow_redirects=True, transport=transport
        )

    # -- helpers -------------------------------------------------------------
    def _raise_for(self, resp: httpx.Response, what: str) -> None:
        if resp.is_success:
            return
        if resp.status_code == 404:
            raise GitHubError(
                f"{what}: not found (or the token has no access).", status_code=404, code="github_not_found"
            )
        if resp.status_code in (401, 403):
            hint = " Rate limit hit — set GITHUB_TOKEN." if resp.headers.get("x-ratelimit-remaining") == "0" else ""
            raise GitHubError(f"{what}: GitHub denied the request ({resp.status_code}).{hint}")
        raise GitHubError(f"{what}: GitHub returned {resp.status_code}.")

    # -- reads ---------------------------------------------------------------
    def get_pull_request(self, ref: PullRef) -> dict[str, Any]:
        resp = self._http.get(f"/repos/{ref.owner}/{ref.repo}/pulls/{ref.number}")
        self._raise_for(resp, "Fetching pull request")
        return resp.json()

    def get_pull_request_diff(self, ref: PullRef) -> str:
        resp = self._http.get(
            f"/repos/{ref.owner}/{ref.repo}/pulls/{ref.number}",
            headers={"Accept": "application/vnd.github.v3.diff"},
        )
        self._raise_for(resp, "Fetching pull request diff")
        return resp.text

    def download_archive(self, repo: str, ref: str | None = None) -> bytes:
        """Download a repo snapshot as a zip (default branch if ``ref`` is None)."""
        suffix = f"/{ref}" if ref else ""
        resp = self._http.get(f"/repos/{repo}/zipball{suffix}", timeout=120.0)
        self._raise_for(resp, "Downloading repository")
        return resp.content

    # -- writes --------------------------------------------------------------
    def post_review(
        self,
        pr: PullRef,
        commit_sha: str,
        body: str,
        comments: list[dict[str, Any]],
        event: str = "COMMENT",
    ) -> None:
        """Post a PR review. Inline comments whose lines aren't in the diff make GitHub
        reject the whole review (422), so we retry with the summary body only."""
        url = f"/repos/{pr.owner}/{pr.repo}/pulls/{pr.number}/reviews"
        payload: dict[str, Any] = {"commit_id": commit_sha, "body": body, "event": event, "comments": comments}
        resp = self._http.post(url, json=payload)
        if resp.status_code == 422 and comments:
            log.warning("Inline comments rejected by GitHub; retrying with summary only")
            payload.pop("comments")
            resp = self._http.post(url, json=payload)
        self._raise_for(resp, "Posting review")

    def close(self) -> None:
        self._http.close()
