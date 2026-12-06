"""Run the full app with a *canned* Claude client — no API key required.

Useful for demos, screenshots and UI development. It indexes this project's own source as the
repository ``demo/code-reviewer`` so the RAG tool loop (search -> read_file -> submit) is visible.

    cd backend && python -m scripts.demo_server      # then start the frontend: npm run dev
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace as NS

import uvicorn

from app.config import Settings
from app.container import Container
from app.main import create_app
from app.rag.vector_store import InMemoryVectorStore

DEMO_REPO = "demo/code-reviewer"


def _findings(citation: str | None) -> list[dict]:
    cites = [citation] if citation else []
    return [
        {"file": "app/users.py", "line": 13, "severity": "critical", "category": "security",
         "title": "SQL injection in find_user",
         "body": "`username` is interpolated straight into the SQL string, so a value like `' OR '1'='1` returns "
                 "every row and `'; DROP TABLE users; --` can modify data.\n\nUse a parameterised query instead.",
         "suggestion": 'cur = conn.execute(\n    "SELECT id, name, password FROM users WHERE name = ?", (username,)\n)',
         "confidence": 0.97, "citations": cites},
        {"file": "app/users.py", "line": 19, "severity": "high", "category": "security",
         "title": "Passwords hashed with unsalted MD5",
         "body": "MD5 is fast and unsalted, so leaked hashes can be cracked with rainbow tables in seconds. "
                 "The comparison is also not constant-time, which leaks timing information.",
         "suggestion": "from argon2 import PasswordHasher\n\nph = PasswordHasher()\nph.verify(user.password_hash, password)",
         "confidence": 0.93},
        {"file": "app/config.py", "line": 3, "severity": "high", "category": "security",
         "title": "Hard-coded SECRET_KEY",
         "body": "The signing key is committed to source control, so anyone with repo access can forge sessions. "
                 "Load it from the environment and fail fast when it is missing.",
         "suggestion": 'SECRET_KEY = os.environ["SECRET_KEY"]', "confidence": 0.95},
        {"file": "app/config.py", "line": 4, "severity": "medium", "category": "bug",
         "title": "DEBUG defaults to enabled",
         "body": "When `DEBUG` is unset the default string `\"true\"` turns debug mode **on**, which is the unsafe "
                 "direction for production. Default to `\"false\"`.",
         "suggestion": 'DEBUG = os.getenv("DEBUG", "false") == "true"', "confidence": 0.86},
        {"file": "app/users.py", "line": None, "severity": "low", "category": "testing",
         "title": "No tests for the new login path",
         "body": "`login` and `find_user` ship without tests; a regression test for the injection case would pin the fix.",
         "confidence": 0.7},
        {"file": "app/users.py", "line": 8, "severity": "info", "category": "style",
         "title": "Naming nit", "body": "Maybe rename `get_connection`?", "confidence": 0.2},
    ]


class DemoClaude:
    """Mimics ``anthropic.Anthropic().messages.create`` with a fixed, believable agent trajectory."""

    def __init__(self, delay: float = 0.9) -> None:
        self.messages = self
        self.delay = delay

    def create(self, **kw):  # noqa: ANN003
        time.sleep(self.delay)
        tool_names = {t["name"] for t in kw["tools"]}
        results = [m for m in kw["messages"] if m["role"] == "user" and isinstance(m["content"], list)]
        usage = NS(input_tokens=2400, output_tokens=620, cache_read_input_tokens=0, cache_creation_input_tokens=0)

        if "search_codebase" in tool_names and len(results) == 0:
            blocks = [
                NS(type="text", text="The change adds DB access and credential handling. Let me check how the "
                                     "codebase usually queries storage and handles secrets."),
                NS(type="tool_use", id="demo_1", name="search_codebase",
                   input={"query": "sqlite query parameters connection", "k": 4}),
            ]
        elif "read_file" in tool_names and len(results) == 1:
            blocks = [NS(type="tool_use", id="demo_2", name="read_file",
                         input={"path": "app/storage/reviews.py", "start_line": 40, "end_line": 70})]
        else:
            citation = None
            for m in results:
                for part in m["content"]:
                    match = re.match(r"\[([^\]]+)\]", str(part.get("content", "")))
                    if match:
                        citation = match.group(1)
                        break
            blocks = [NS(type="tool_use", id="demo_3", name="submit_review", input={
                "summary": "This change adds login against SQLite but introduces a SQL injection and weak password "
                           "hashing, and commits a secret key. Related code in the repo consistently uses "
                           "parameterised queries, so the new query is also inconsistent with local conventions.",
                "verdict": "request_changes", "findings": _findings(citation)})]
        return NS(content=blocks, usage=usage, stop_reason="tool_use")


def main() -> None:
    settings = Settings(data_dir=Path("./data-demo"), vector_backend="memory", environment="development")
    container = Container.build(settings, anthropic_client=DemoClaude(), store=InMemoryVectorStore())
    container.indexer.index_local(DEMO_REPO, Path(__file__).resolve().parents[1] / "app")
    uvicorn.run(create_app(settings, container), host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
