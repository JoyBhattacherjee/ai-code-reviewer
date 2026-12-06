"""Repository indexing: fetch files, chunk them, embed into the vector store, cache sources on disk."""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import threading
import zipfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from app.config import Settings
from app.errors import AppError, NotFoundError
from app.integrations.github_client import GitHubClient
from app.rag.chunker import LANGUAGES, chunk_file
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore
from app.schemas import RepoMeta, utcnow

log = logging.getLogger(__name__)

IGNORED_DIRS = {
    ".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__", "vendor",
    ".next", "target", ".idea", ".mypy_cache", ".pytest_cache", "coverage",
}
IGNORED_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock", "go.sum"}
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")


def is_indexable(path: str, size: int, max_bytes: int) -> bool:
    p = PurePosixPath(path)
    if any(part in IGNORED_DIRS for part in p.parts):
        return False
    if p.name in IGNORED_FILES or p.name.endswith((".min.js", ".min.css", ".map")):
        return False
    return p.suffix.lower() in LANGUAGES and 0 < size <= max_bytes


def _slug(repo: str) -> str:
    return repo.replace("/", "__")


class RepoIndexer:
    def __init__(
        self, settings: Settings, store: VectorStore, retriever: HybridRetriever, github: GitHubClient
    ) -> None:
        self._s = settings
        self._store = store
        self._retriever = retriever
        self._github = github
        self._lock = threading.Lock()
        settings.repos_dir.mkdir(parents=True, exist_ok=True)

    # -- paths / metadata ----------------------------------------------------
    def _dir(self, repo: str) -> Path:
        if not REPO_RE.match(repo):
            raise AppError("Repository must look like 'owner/name'.", status_code=422)
        return self._s.repos_dir / _slug(repo)

    def _write_meta(self, meta: RepoMeta) -> None:
        d = self._dir(meta.repo)
        d.mkdir(parents=True, exist_ok=True)
        (d / "meta.json").write_text(meta.model_dump_json(indent=2))

    def get(self, repo: str) -> RepoMeta | None:
        f = self._dir(repo) / "meta.json"
        if not f.exists():
            return None
        return RepoMeta.model_validate(json.loads(f.read_text()))

    def list(self) -> list[RepoMeta]:
        metas = []
        for f in sorted(self._s.repos_dir.glob("*/meta.json")):
            try:
                metas.append(RepoMeta.model_validate(json.loads(f.read_text())))
            except (ValueError, OSError):
                log.warning("Ignoring unreadable repo metadata: %s", f)
        return metas

    def is_ready(self, repo: str | None) -> bool:
        if not repo:
            return False
        meta = self.get(repo)
        return bool(meta and meta.status == "ready")

    def mark_indexing(self, repo: str, ref: str | None, local: bool = False) -> RepoMeta:
        meta = RepoMeta(repo=repo, ref=ref, status="indexing", local=local)
        self._write_meta(meta)
        return meta

    def delete(self, repo: str) -> None:
        if not self.get(repo):
            raise NotFoundError(f"Repository '{repo}' is not indexed.")
        self._store.delete_repo(repo)
        self._retriever.invalidate(repo)
        shutil.rmtree(self._dir(repo), ignore_errors=True)

    # -- reading cached sources ----------------------------------------------
    def read_file(self, repo: str, path: str, start: int | None = None, end: int | None = None, max_lines: int = 200) -> str:
        base = (self._dir(repo) / "files").resolve()
        target = (base / path).resolve()
        if base not in target.parents or not target.is_file():
            raise NotFoundError(f"File '{path}' not found in indexed snapshot of {repo}.")
        lines = target.read_text(errors="replace").splitlines()
        lo = max((start or 1), 1)
        hi = min(end or lo + max_lines - 1, len(lines), lo + max_lines - 1)
        body = "\n".join(f"{i:>5} | {lines[i - 1]}" for i in range(lo, hi + 1))
        return f"{path} (lines {lo}-{hi} of {len(lines)})\n{body}"

    # -- indexing ------------------------------------------------------------
    def index_github(self, repo: str, ref: str | None = None) -> RepoMeta:
        try:
            data = self._github.download_archive(repo, ref)
            return self._index(repo, ref, self._iter_zip(data), local=False)
        except Exception as exc:  # noqa: BLE001 - recorded on the meta record
            return self._fail(repo, ref, exc, local=False)

    def index_local(self, repo: str, root: Path) -> RepoMeta:
        try:
            return self._index(repo, None, self._iter_dir(root), local=True)
        except Exception as exc:  # noqa: BLE001
            return self._fail(repo, None, exc, local=True)

    def _fail(self, repo: str, ref: str | None, exc: Exception, local: bool) -> RepoMeta:
        log.exception("Indexing %s failed", repo)
        message = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
        meta = RepoMeta(repo=repo, ref=ref, status="failed", error=message, local=local)
        self._write_meta(meta)
        return meta

    def _iter_zip(self, data: bytes) -> Iterator[tuple[str, str]]:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                rel = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
                if not rel or not is_indexable(rel, info.file_size, self._s.max_file_bytes):
                    continue
                raw = zf.read(info)
                if b"\x00" in raw[:1024]:
                    continue
                yield rel, raw.decode("utf-8", errors="replace")

    def _iter_dir(self, root: Path) -> Iterator[tuple[str, str]]:
        for f in sorted(root.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(root).as_posix()
            if not is_indexable(rel, f.stat().st_size, self._s.max_file_bytes):
                continue
            raw = f.read_bytes()
            if b"\x00" in raw[:1024]:
                continue
            yield rel, raw.decode("utf-8", errors="replace")

    def _index(self, repo: str, ref: str | None, files: Iterator[tuple[str, str]], local: bool) -> RepoMeta:
        with self._lock:  # one index build at a time keeps memory and Chroma writes predictable
            self.mark_indexing(repo, ref, local)
            self._store.delete_repo(repo)
            self._retriever.invalidate(repo)
            files_dir = self._dir(repo) / "files"
            shutil.rmtree(files_dir, ignore_errors=True)
            files_dir.mkdir(parents=True)
            base = files_dir.resolve()

            n_files = n_chunks = 0
            batch = []
            for rel, text in files:
                if n_files >= self._s.max_repo_files:
                    log.warning("Hit max_repo_files (%d) for %s", self._s.max_repo_files, repo)
                    break
                dest = (base / rel).resolve()
                if base not in dest.parents:  # zip-slip guard
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text)
                chunks = chunk_file(repo, rel, text)
                batch.extend(chunks)
                n_files += 1
                n_chunks += len(chunks)
                if len(batch) >= 200:
                    self._store.upsert(batch)
                    batch = []
            if batch:
                self._store.upsert(batch)
            self._retriever.invalidate(repo)

            meta = RepoMeta(
                repo=repo, ref=ref, status="ready", files=n_files, chunks=n_chunks,
                indexed_at=utcnow(), local=local,
            )
            self._write_meta(meta)
            log.info("Indexed %s: %d files, %d chunks", repo, n_files, n_chunks)
            return meta
