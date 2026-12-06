"""Unified diff parsing and prompt rendering."""

from __future__ import annotations

import re

from app.schemas import DiffFile, DiffHunk, DiffLine

_GIT_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def _clean_path(raw: str) -> str:
    raw = raw.split("\t")[0].strip()
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    return raw


def parse_unified_diff(text: str) -> list[DiffFile]:
    """Parse a unified diff (``git diff`` or plain ``diff -u``) into structured files.

    Hunk bodies are consumed by line counts from the ``@@`` header, so lines that
    merely *look* like headers (``--- foo`` inside a hunk) are handled correctly.
    """
    files: list[DiffFile] = []
    current: DiffFile | None = None
    hunk: DiffHunk | None = None
    rem_old = rem_new = old_no = new_no = 0

    for raw in text.splitlines():
        # ---- inside a hunk body ------------------------------------------
        if rem_old > 0 or rem_new > 0:
            if raw.startswith("\\") or hunk is None or current is None:
                continue
            tag, content = raw[:1], raw[1:]
            if tag == "+":
                hunk.lines.append(DiffLine(type="add", new_no=new_no, content=content))
                new_no += 1
                rem_new = max(0, rem_new - 1)
                current.additions += 1
            elif tag == "-":
                hunk.lines.append(DiffLine(type="del", old_no=old_no, content=content))
                old_no += 1
                rem_old = max(0, rem_old - 1)
                current.deletions += 1
            else:  # context (a blank context line may have lost its leading space)
                hunk.lines.append(
                    DiffLine(type="context", old_no=old_no, new_no=new_no, content=content)
                )
                old_no += 1
                new_no += 1
                rem_old = max(0, rem_old - 1)
                rem_new = max(0, rem_new - 1)
            continue

        if raw.startswith("\\"):  # "\ No newline at end of file"
            continue

        # ---- headers -------------------------------------------------------
        m = _GIT_HEADER.match(raw)
        if m:
            current = DiffFile(path=m.group(2), old_path=m.group(1))
            files.append(current)
            hunk = None
            continue

        if raw.startswith("--- "):
            if current is None or current.hunks:
                current = DiffFile(path="")
                files.append(current)
            path = _clean_path(raw[4:])
            if path == "/dev/null":
                current.status = "added"
            else:
                current.old_path = path
            hunk = None
            continue

        if raw.startswith("+++ ") and current is not None:
            path = _clean_path(raw[4:])
            if path == "/dev/null":
                current.status = "deleted"
                current.path = current.old_path or current.path
            else:
                current.path = path
            continue

        if current is not None:
            if raw.startswith("new file mode"):
                current.status = "added"
                continue
            if raw.startswith("deleted file mode"):
                current.status = "deleted"
                continue
            if raw.startswith("rename from "):
                current.old_path = raw[len("rename from "):].strip()
                current.status = "renamed"
                continue
            if raw.startswith("rename to "):
                current.path = raw[len("rename to "):].strip()
                current.status = "renamed"
                continue
            if raw.startswith("Binary files ") or raw.startswith("GIT binary patch"):
                current.binary = True
                continue

        hm = _HUNK.match(raw)
        if hm:
            if current is None:
                current = DiffFile(path="unknown")
                files.append(current)
            old_start, new_start = int(hm.group(1)), int(hm.group(3))
            rem_old = int(hm.group(2)) if hm.group(2) is not None else 1
            rem_new = int(hm.group(4)) if hm.group(4) is not None else 1
            old_no, new_no = old_start, new_start
            hunk = DiffHunk(header=raw, old_start=old_start, new_start=new_start)
            current.hunks.append(hunk)

    return [f for f in files if f.path]


def visible_new_lines(file: DiffFile) -> set[int]:
    """New-side line numbers that appear in the diff (added + context lines)."""
    return {
        line.new_no
        for hunk in file.hunks
        for line in hunk.lines
        if line.new_no is not None
    }


def render_diff_for_prompt(files: list[DiffFile], max_chars: int) -> tuple[str, bool]:
    """Render files as annotated text where every added/context line carries its
    NEW-file line number, so the model can cite exact lines. Returns (text, truncated)."""
    parts: list[str] = []
    total = 0
    truncated = False
    for f in files:
        header = f"=== FILE: {f.path} ({f.status}, +{f.additions} -{f.deletions}) ==="
        body: list[str] = [header]
        if f.binary:
            body.append("(binary file)")
        for hunk in f.hunks:
            body.append(hunk.header)
            for ln in hunk.lines:
                if ln.type == "add":
                    body.append(f"{ln.new_no:>5} |+{ln.content}")
                elif ln.type == "context":
                    body.append(f"{ln.new_no:>5} | {ln.content}")
                else:
                    body.append(f"      |-{ln.content}")
        chunk = "\n".join(body)
        if total + len(chunk) > max_chars:
            truncated = True
            remaining = max_chars - total
            if remaining > 500:
                parts.append(chunk[:remaining] + "\n... (file truncated)")
            parts.append(f"\n[{len(files) - len(parts)} file(s) omitted: diff exceeds size limit]")
            break
        parts.append(chunk)
        total += len(chunk)
    return "\n\n".join(parts), truncated
