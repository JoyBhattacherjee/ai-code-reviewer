from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Response

from app.api.deps import get_container
from app.container import Container
from app.errors import NotFoundError
from app.schemas import IndexRequest, RepoMeta

router = APIRouter(prefix="/api/repos", tags=["repositories"])


@router.get("", response_model=list[RepoMeta])
def list_repos(c: Container = Depends(get_container)) -> list[RepoMeta]:
    return c.indexer.list()


@router.post("/index", response_model=RepoMeta, status_code=202)
def index_repo(
    req: IndexRequest, background: BackgroundTasks, c: Container = Depends(get_container)
) -> RepoMeta:
    """Download a GitHub repository snapshot and index it for retrieval (runs in the background)."""
    meta = c.indexer.mark_indexing(req.repo, req.ref)
    background.add_task(c.indexer.index_github, req.repo, req.ref)
    return meta


@router.get("/{owner}/{name}", response_model=RepoMeta)
def get_repo(owner: str, name: str, c: Container = Depends(get_container)) -> RepoMeta:
    meta = c.indexer.get(f"{owner}/{name}")
    if meta is None:
        raise NotFoundError(f"Repository '{owner}/{name}' is not indexed.")
    return meta


@router.delete("/{owner}/{name}", status_code=204)
def delete_repo(owner: str, name: str, c: Container = Depends(get_container)) -> Response:
    c.indexer.delete(f"{owner}/{name}")
    return Response(status_code=204)
