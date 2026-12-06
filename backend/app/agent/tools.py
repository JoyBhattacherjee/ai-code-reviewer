"""Tool definitions exposed to Claude."""

from __future__ import annotations

from typing import Any

from app.schemas import Category, Severity, Verdict

SEARCH_CODEBASE: dict[str, Any] = {
    "name": "search_codebase",
    "description": (
        "Semantic + keyword search over the indexed repository (base branch snapshot). Returns the most "
        "relevant code chunks with file path and line range. Use it to find definitions, callers, similar "
        "code, tests and conventions related to the change."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Natural language or identifiers, e.g. 'parse_token error handling'."},
            "k": {"type": "integer", "minimum": 1, "maximum": 10, "description": "Number of chunks (default 5)."},
        },
        "required": ["query"],
    },
}

READ_FILE: dict[str, Any] = {
    "name": "read_file",
    "description": (
        "Read a file from the indexed repository snapshot with line numbers (max 200 lines per call). "
        "Use after search_codebase when you need the surrounding code."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Repo-relative path, e.g. 'src/app/db.py'."},
            "start_line": {"type": "integer", "minimum": 1},
            "end_line": {"type": "integer", "minimum": 1},
        },
        "required": ["path"],
    },
}

_FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "file": {"type": "string", "description": "Path of the changed file, exactly as in the diff."},
        "line": {"type": ["integer", "null"], "description": "NEW-file line number, or null for file-level."},
        "severity": {"type": "string", "enum": [s.value for s in Severity]},
        "category": {"type": "string", "enum": [c.value for c in Category]},
        "title": {"type": "string", "description": "Short headline (max ~80 chars)."},
        "body": {"type": "string", "description": "What is wrong, why it matters, and the failure scenario. Markdown allowed."},
        "suggestion": {"type": ["string", "null"], "description": "Concrete fix or replacement code."},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "citations": {"type": "array", "items": {"type": "string"}, "description": "Repo refs like 'path.py:10-40'."},
    },
    "required": ["file", "severity", "category", "title", "body", "confidence"],
}

SUBMIT_REVIEW: dict[str, Any] = {
    "name": "submit_review",
    "description": "Submit the final pull request review. Call exactly once when you are done.",
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "2-5 sentence overview of the change and your assessment."},
            "verdict": {"type": "string", "enum": [v.value for v in Verdict]},
            "findings": {"type": "array", "items": _FINDING_SCHEMA},
        },
        "required": ["summary", "verdict", "findings"],
    },
}
