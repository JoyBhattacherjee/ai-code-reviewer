"""Command line helpers.

    python -m app.cli index owner/name [--ref main]
    python -m app.cli index-local my/project ./path/to/checkout
    python -m app.cli review --diff-file change.patch [--repo owner/name]
    python -m app.cli review --pr https://github.com/owner/name/pull/123
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.config import get_settings
from app.container import Container
from app.logging_config import configure_logging
from app.schemas import ReviewRequest, ReviewStatus


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-code-reviewer")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index", help="Index a GitHub repository for RAG")
    p.add_argument("repo")
    p.add_argument("--ref")

    p = sub.add_parser("index-local", help="Index a local directory under a repo name")
    p.add_argument("repo")
    p.add_argument("path", type=Path)

    p = sub.add_parser("review", help="Run a review and print the result")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--pr")
    src.add_argument("--diff-file", type=Path)
    p.add_argument("--repo")
    p.add_argument("--no-rag", action="store_true")

    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)
    c = Container.build(settings)

    if args.cmd == "index":
        meta = c.indexer.index_github(args.repo, args.ref)
        print(f"{meta.repo}: {meta.status} — {meta.files} files, {meta.chunks} chunks {meta.error or ''}")
        return 0 if meta.status == "ready" else 1

    if args.cmd == "index-local":
        meta = c.indexer.index_local(args.repo, args.path)
        print(f"{meta.repo}: {meta.status} — {meta.files} files, {meta.chunks} chunks {meta.error or ''}")
        return 0 if meta.status == "ready" else 1

    c.require_anthropic()
    req = ReviewRequest(
        pr_url=args.pr,
        diff=args.diff_file.read_text() if args.diff_file else None,
        repo=args.repo,
        use_rag=not args.no_rag,
    )
    review = c.service.create(req)
    c.service.execute(review.id, req)
    review = c.reviews.require(review.id)
    if review.status != ReviewStatus.COMPLETED:
        print(f"Review failed: {review.error}", file=sys.stderr)
        return 1
    print(f"\n{review.title} — verdict: {review.verdict.value if review.verdict else '?'}\n{review.summary}\n")
    for f in review.findings:
        loc = f"{f.file}:{f.line}" if f.line else f.file
        print(f"[{f.severity.value.upper():8}] {loc} — {f.title} ({f.confidence:.0%})\n    {f.body}\n")
    print(f"tokens: in={review.usage.input_tokens} out={review.usage.output_tokens}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
