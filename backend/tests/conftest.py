from __future__ import annotations

from types import SimpleNamespace as NS
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import Container
from app.main import create_app
from app.rag.vector_store import InMemoryVectorStore

SAMPLE_DIFF = "\n".join(
    [
        "diff --git a/app/auth.py b/app/auth.py",
        "index 111..222 100644",
        "--- a/app/auth.py",
        "+++ b/app/auth.py",
        "@@ -10,5 +10,7 @@ def login(user, password):",
        "     user = db.find(user)",
        "+    if user.password == password:",
        "+        return make_token(user)",
        "     return None",
        " ",
        " def logout():",
        "     pass",
        "diff --git a/README.md b/README.md",
        "new file mode 100644",
        "--- /dev/null",
        "+++ b/README.md",
        "@@ -0,0 +1,2 @@",
        "+# Hello",
        "+World",
        "",
    ]
)

REPO_FILES = {
    "app/auth.py": (
        "import hashlib\n\n"
        "def hash_password(raw):\n    return hashlib.sha256(raw.encode()).hexdigest()\n\n"
        "def make_token(user):\n    return f'token-{user.id}'\n\n"
        "def verify_password(user, raw):\n    return user.password_hash == hash_password(raw)\n"
    ),
    "app/db.py": "class DB:\n    def find(self, name):\n        return self.rows.get(name)\n",
}


def tool_use(name: str, payload: dict[str, Any], tid: str = "tu_1") -> NS:
    return NS(type="tool_use", id=tid, name=name, input=payload)


def text(t: str) -> NS:
    return NS(type="text", text=t)


class FakeAnthropic:
    """Scripted stand-in for ``anthropic.Anthropic`` (``client.messages.create``)."""

    def __init__(self, script: list[list[NS]]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []
        self.messages = self

    def create(self, **kwargs: Any) -> NS:
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError("FakeAnthropic script exhausted")
        usage = NS(input_tokens=100, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return NS(content=self.script.pop(0), usage=usage, stop_reason="tool_use")


def good_submission() -> dict[str, Any]:
    return {
        "summary": "Adds plaintext password comparison.",
        "verdict": "request_changes",
        "findings": [
            {"file": "app/auth.py", "line": 11, "severity": "critical", "category": "security",
             "title": "Plaintext password comparison", "body": "Compares raw password to stored value.",
             "suggestion": "Use verify_password()", "confidence": 0.95, "citations": ["app/auth.py:9-10"]},
            {"file": "app/auth.py", "line": 12, "severity": "low", "category": "style",
             "title": "Hunch", "body": "Not sure.", "confidence": 0.2},
            {"file": "does/not/exist.py", "line": 1, "severity": "high", "category": "bug",
             "title": "Ghost", "body": "File not in diff.", "confidence": 0.9},
            {"file": "app/auth.py", "line": 40, "severity": "medium", "category": "testing",
             "title": "No tests added", "body": "No tests cover the new branch.", "confidence": 0.8},
            {"file": "app/auth.py", "line": 11, "severity": "critical", "category": "security",
             "title": "plaintext password comparison", "body": "Duplicate.", "confidence": 0.9},
        ],
    }


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path / "data", vector_backend="memory", environment="test",
                    anthropic_api_key="", github_webhook_secret="s3cret")


@pytest.fixture
def make_client(settings):
    def _make(script: list[list[NS]] | None = None) -> tuple[TestClient, Container, FakeAnthropic | None]:
        fake = FakeAnthropic(script) if script is not None else None
        container = Container.build(settings, anthropic_client=fake, store=InMemoryVectorStore())
        return TestClient(create_app(settings, container)), container, fake

    return _make
