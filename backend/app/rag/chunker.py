"""Syntax-aware code chunking.

Python files are split on function / class boundaries using :mod:`ast`; oversized
symbols and every other language fall back to overlapping line windows that prefer
to break on blank lines. Syntax-aware chunks retrieve far better than fixed-size ones.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath

LANGUAGES = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript",
    ".tsx": "typescript", ".go": "go", ".rs": "rust", ".java": "java", ".kt": "kotlin",
    ".rb": "ruby", ".php": "php", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp",
    ".cs": "csharp", ".swift": "swift", ".scala": "scala", ".sh": "shell", ".sql": "sql",
    ".md": "markdown", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".json": "json",
    ".html": "html", ".css": "css", ".scss": "css",
}


def detect_language(path: str) -> str:
    return LANGUAGES.get(PurePosixPath(path).suffix.lower(), "text")


@dataclass(frozen=True)
class CodeChunk:
    id: str
    repo: str
    path: str
    start_line: int
    end_line: int
    symbol: str | None
    language: str
    content: str

    @property
    def ref(self) -> str:
        return f"{self.path}:{self.start_line}-{self.end_line}"

    @property
    def embedding_text(self) -> str:
        """Header line + content. The header gives retrievers path/symbol signal."""
        return f"# {self.path} :: {self.symbol or self.language}\n{self.content}"

    def to_metadata(self) -> dict[str, str | int]:
        return {
            "repo": self.repo,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "symbol": self.symbol or "",
            "language": self.language,
        }

    @classmethod
    def from_stored(cls, chunk_id: str, meta: dict, document: str) -> "CodeChunk":
        content = document.split("\n", 1)[1] if "\n" in document else document
        return cls(
            id=chunk_id,
            repo=str(meta["repo"]),
            path=str(meta["path"]),
            start_line=int(meta["start_line"]),
            end_line=int(meta["end_line"]),
            symbol=str(meta.get("symbol") or "") or None,
            language=str(meta.get("language") or "text"),
            content=content,
        )


def _make(repo: str, path: str, start: int, lines: list[str], symbol: str | None, lang: str) -> CodeChunk:
    end = start + len(lines) - 1
    digest = hashlib.sha1(f"{repo}:{path}:{start}:{end}".encode()).hexdigest()[:16]
    return CodeChunk(digest, repo, path, start, end, symbol, lang, "\n".join(lines))


def _chunk_windows(
    repo: str,
    path: str,
    lines: list[str],
    language: str,
    *,
    symbol: str | None = None,
    line_offset: int = 0,
    window: int = 60,
    overlap: int = 10,
) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    n = len(lines)
    start = 0
    while start < n:
        end = min(start + window, n)
        if end < n:  # prefer breaking at a blank line near the end of the window
            for i in range(end - 1, max(start + window - 15, start), -1):
                if not lines[i].strip():
                    end = i + 1
                    break
        segment = lines[start:end]
        if any(s.strip() for s in segment):
            chunks.append(_make(repo, path, line_offset + start + 1, segment, symbol, language))
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _node_start(node: ast.AST) -> int:
    decorators = getattr(node, "decorator_list", [])
    return min([d.lineno for d in decorators] + [node.lineno])  # type: ignore[attr-defined]


def _chunk_python(repo: str, path: str, text: str, lines: list[str], max_lines: int) -> list[CodeChunk] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None

    chunks: list[CodeChunk] = []
    covered = [False] * len(lines)

    def add(start: int, end: int, symbol: str) -> None:  # 1-based inclusive
        for i in range(start - 1, end):
            covered[i] = True
        segment = lines[start - 1 : end]
        if len(segment) > max_lines:
            chunks.extend(
                _chunk_windows(repo, path, segment, "python", symbol=symbol, line_offset=start - 1)
            )
        elif any(s.strip() for s in segment):
            chunks.append(_make(repo, path, start, segment, symbol, "python"))

    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in tree.body:
        if isinstance(node, funcs):
            add(_node_start(node), node.end_lineno or node.lineno, node.name)
        elif isinstance(node, ast.ClassDef):
            start, end = _node_start(node), node.end_lineno or node.lineno
            if end - start + 1 <= max_lines:
                add(start, end, node.name)
            else:
                for member in node.body:
                    if isinstance(member, funcs):
                        add(_node_start(member), member.end_lineno or member.lineno, f"{node.name}.{member.name}")

    # Whatever is left (imports, constants, class headers, scripts) becomes module chunks.
    i = 0
    while i < len(lines):
        if covered[i] or not lines[i].strip():
            i += 1
            continue
        j = i
        while j < len(lines) and not covered[j]:
            j += 1
        end = j
        while end > i and not lines[end - 1].strip():
            end -= 1
        add(i + 1, end, "<module>")
        i = j

    chunks.sort(key=lambda c: c.start_line)
    return chunks


def chunk_file(repo: str, path: str, text: str, max_lines: int = 120) -> list[CodeChunk]:
    if not text.strip():
        return []
    language = detect_language(path)
    lines = text.splitlines()
    if language == "python":
        chunks = _chunk_python(repo, path, text, lines, max_lines)
        if chunks is not None:
            return chunks
    return _chunk_windows(repo, path, lines, language)
