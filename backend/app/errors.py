"""Domain errors that map cleanly to HTTP responses."""

from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "app_error"

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConfigError(AppError):
    status_code = 503
    code = "not_configured"


class GitHubError(AppError):
    status_code = 502
    code = "github_error"


class AgentError(AppError):
    status_code = 502
    code = "agent_error"
