"""The review agent: a bounded tool-use loop around the Claude Messages API.

Flow
----
1. (RAG) Pre-fetch repository chunks related to each changed file.
2. Send diff + context to Claude with tools: ``search_codebase``, ``read_file``, ``submit_review``.
3. Execute tool calls and feed results back until Claude calls ``submit_review``
   (the final step forces it, so the loop always terminates).
4. Validate and clean the findings (drop low confidence / off-diff, snap line numbers, dedupe).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agent.tools import READ_FILE, SEARCH_CODEBASE, SUBMIT_REVIEW
from app.config import Settings
from app.errors import AgentError, AppError
from app.rag.indexer import RepoIndexer
from app.rag.retriever import HybridRetriever, Retrieved
from app.schemas import (
    SEVERITY_ORDER,
    AgentEvent,
    DiffFile,
    Finding,
    ReviewSubmission,
    Usage,
    Verdict,
)
from app.services.diff_parser import render_diff_for_prompt, visible_new_lines

log = logging.getLogger(__name__)
EventCallback = Callable[[AgentEvent], None]


@dataclass
class AgentResult:
    summary: str
    verdict: Verdict
    findings: list[Finding]
    usage: Usage
    rag_chunks_used: int
    rag_active: bool


def _block_to_dict(block: Any) -> dict[str, Any]:
    kind = getattr(block, "type", None)
    if kind == "text":
        return {"type": "text", "text": block.text}
    if kind == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input)}
    raise AgentError(f"Unsupported content block type from model: {kind!r}")


def _format_chunk(r: Retrieved, limit: int = 1800) -> str:
    c = r.chunk
    body = c.content if len(c.content) <= limit else c.content[:limit] + "\n... (truncated)"
    label = f" ({c.symbol})" if c.symbol else ""
    return f"[{c.ref}]{label}\n```{c.language}\n{body}\n```"


class ReviewAgent:
    def __init__(
        self,
        client: Any,
        settings: Settings,
        retriever: HybridRetriever | None = None,
        indexer: RepoIndexer | None = None,
    ) -> None:
        self.client = client
        self.s = settings
        self.retriever = retriever
        self.indexer = indexer

    # ------------------------------------------------------------------ public
    def run(
        self,
        *,
        title: str,
        description: str,
        files: list[DiffFile],
        repo: str | None,
        use_rag: bool,
        on_event: EventCallback,
    ) -> AgentResult:
        rag_active = bool(
            use_rag and repo and self.retriever and self.indexer and self.indexer.is_ready(repo)
        )
        if use_rag and not rag_active:
            on_event(AgentEvent(kind="warning", title="Repository not indexed — reviewing from the diff only"))

        diff_text, truncated = render_diff_for_prompt(files, self.s.max_diff_chars)
        if truncated:
            on_event(AgentEvent(kind="warning", title="Diff truncated to fit the size limit"))

        seen: dict[str, Retrieved] = {}
        related = ""
        if rag_active:
            related = self._prefetch(repo, files, seen, on_event)  # type: ignore[arg-type]

        prompt = build_user_prompt(
            title=title,
            description=description,
            files_overview="\n".join(f"- {f.path} ({f.status}, +{f.additions} -{f.deletions})" for f in files),
            diff_text=diff_text,
            related_code=related,
            truncated=truncated,
            rag_active=rag_active,
        )
        tools = [SEARCH_CODEBASE, READ_FILE, SUBMIT_REVIEW] if rag_active else [SUBMIT_REVIEW]
        system = [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        usage = Usage()

        on_event(AgentEvent(kind="info", title=f"Asking {self.s.claude_model} to review {len(files)} file(s)"))

        for step in range(1, self.s.agent_max_steps + 1):
            force_submit = (not rag_active) or step == self.s.agent_max_steps
            kwargs: dict[str, Any] = dict(
                model=self.s.claude_model,
                max_tokens=self.s.claude_max_tokens,
                system=system,
                tools=tools,
                messages=messages,
            )
            if force_submit:
                kwargs["tool_choice"] = {"type": "tool", "name": "submit_review"}

            response = self.client.messages.create(**kwargs)
            usage.add(response.usage)
            blocks = [_block_to_dict(b) for b in response.content]
            messages.append({"role": "assistant", "content": blocks})

            for b in blocks:
                if b["type"] == "text" and b["text"].strip():
                    on_event(AgentEvent(kind="thinking", title="Claude", detail=b["text"].strip()[:600]))

            tool_uses = [b for b in blocks if b["type"] == "tool_use"]
            if not tool_uses:
                messages.append({"role": "user", "content": "Please finish by calling the submit_review tool."})
                continue

            results: list[dict[str, Any]] = []
            submission: ReviewSubmission | None = None
            for tu in tool_uses:
                content, is_error, sub = self._handle_tool(tu, repo, seen, on_event)
                if sub is not None:
                    submission = sub
                results.append(
                    {"type": "tool_result", "tool_use_id": tu["id"], "content": content, "is_error": is_error}
                )
            messages.append({"role": "user", "content": results})

            if submission is not None:
                return self._finalize(submission, files, usage, len(seen), rag_active, on_event)

        raise AgentError("The model did not submit a valid review within the step budget.")

    # ------------------------------------------------------------------ tools
    def _prefetch(
        self, repo: str, files: list[DiffFile], seen: dict[str, Retrieved], on_event: EventCallback
    ) -> str:
        assert self.retriever is not None
        found: dict[str, Retrieved] = {}
        for f in files:
            added = "\n".join(ln.content for h in f.hunks for ln in h.lines if ln.type == "add")[:800]
            for r in self.retriever.search(repo, f"{f.path}\n{added}", k=3):
                prev = found.get(r.chunk.id)
                if prev is None or r.score > prev.score:
                    found[r.chunk.id] = r
        top = sorted(found.values(), key=lambda r: r.score, reverse=True)[: self.s.prefetch_chunks]
        for r in top:
            seen[r.chunk.id] = r
        on_event(
            AgentEvent(
                kind="tool_result",
                title=f"Retrieved {len(top)} related code chunk(s) from {repo}",
                detail="\n".join(r.chunk.ref for r in top) or None,
            )
        )
        return "\n\n".join(_format_chunk(r) for r in top)

    def _handle_tool(
        self, tu: dict[str, Any], repo: str | None, seen: dict[str, Retrieved], on_event: EventCallback
    ) -> tuple[str, bool, ReviewSubmission | None]:
        name, args = tu["name"], tu.get("input") or {}
        try:
            if name == "submit_review":
                on_event(AgentEvent(kind="tool_call", title="submit_review", detail=f"{len(args.get('findings', []))} finding(s)"))
                return "Review submitted.", False, ReviewSubmission.model_validate(args)
            if name == "search_codebase" and repo and self.retriever:
                query = str(args.get("query", "")).strip()
                k = max(1, min(int(args.get("k") or 5), 10))
                on_event(AgentEvent(kind="tool_call", title="search_codebase", detail=query))
                hits = self.retriever.search(repo, query, k)
                for h in hits:
                    seen.setdefault(h.chunk.id, h)
                on_event(AgentEvent(kind="tool_result", title=f"{len(hits)} chunk(s)", detail="\n".join(h.chunk.ref for h in hits) or None))
                return ("\n\n".join(_format_chunk(h) for h in hits) or "No results."), False, None
            if name == "read_file" and repo and self.indexer:
                path = str(args.get("path", ""))
                on_event(AgentEvent(kind="tool_call", title="read_file", detail=path))
                text = self.indexer.read_file(repo, path, args.get("start_line"), args.get("end_line"))
                on_event(AgentEvent(kind="tool_result", title=f"Read {path}"))
                return text, False, None
            return f"Unknown or unavailable tool: {name}", True, None
        except ValidationError as exc:
            on_event(AgentEvent(kind="warning", title="submit_review failed validation; asking model to retry"))
            return f"Invalid review payload, fix and call submit_review again:\n{exc}", True, None
        except AppError as exc:
            return exc.message, True, None
        except Exception as exc:  # noqa: BLE001 - tool errors are returned to the model
            log.exception("Tool %s failed", name)
            return f"Tool error: {exc}", True, None

    # ------------------------------------------------------------------ post-processing
    def _finalize(
        self,
        submission: ReviewSubmission,
        files: list[DiffFile],
        usage: Usage,
        chunks_used: int,
        rag_active: bool,
        on_event: EventCallback,
    ) -> AgentResult:
        by_path = {f.path: f for f in files}
        cleaned: list[Finding] = []
        keys: set[tuple[str, int | None, str]] = set()
        dropped = 0
        for f in submission.findings:
            df = by_path.get(f.file) or by_path.get(f.file.removeprefix("./"))
            if df is None or f.confidence < self.s.min_finding_confidence:
                dropped += 1
                continue
            line = self._snap_line(f.line, df)
            key = (df.path, line, f.title.strip().lower())
            if key in keys:
                dropped += 1
                continue
            keys.add(key)
            cleaned.append(f.model_copy(update={"file": df.path, "line": line, "feedback": None}))

        cleaned.sort(key=lambda f: (SEVERITY_ORDER[f.severity], -f.confidence))
        cleaned = cleaned[: self.s.max_findings]
        if dropped:
            on_event(AgentEvent(kind="info", title=f"Filtered {dropped} low-confidence or off-diff finding(s)"))
        on_event(AgentEvent(kind="info", title=f"Review complete — {len(cleaned)} finding(s)"))
        return AgentResult(submission.summary, submission.verdict, cleaned, usage, chunks_used, rag_active)

    @staticmethod
    def _snap_line(line: int | None, file: DiffFile, tolerance: int = 3) -> int | None:
        if line is None:
            return None
        visible = visible_new_lines(file)
        if line in visible:
            return line
        near = min(visible, key=lambda v: abs(v - line), default=None)
        return near if near is not None and abs(near - line) <= tolerance else None
