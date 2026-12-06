"""Dependency container: wires settings, stores, clients and services together once."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agent.reviewer import ReviewAgent
from app.config import Settings
from app.errors import ConfigError
from app.integrations.github_client import GitHubClient
from app.rag.indexer import RepoIndexer
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import ChromaVectorStore, InMemoryVectorStore, VectorStore
from app.services.review_service import ReviewService
from app.storage.reviews import ReviewRepository


@dataclass
class Container:
    settings: Settings
    reviews: ReviewRepository
    github: GitHubClient
    store: VectorStore
    retriever: HybridRetriever
    indexer: RepoIndexer
    service: ReviewService
    anthropic_client: Any | None

    def require_anthropic(self) -> None:
        if self.anthropic_client is None:
            raise ConfigError("ANTHROPIC_API_KEY is not configured on the server.")

    @classmethod
    def build(
        cls,
        settings: Settings,
        *,
        anthropic_client: Any | None = None,
        store: VectorStore | None = None,
        github: GitHubClient | None = None,
    ) -> "Container":
        settings.data_dir.mkdir(parents=True, exist_ok=True)

        if anthropic_client is None and settings.anthropic_api_key:
            import anthropic

            anthropic_client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=120.0)

        if store is None:
            store = (
                InMemoryVectorStore() if settings.vector_backend == "memory" else ChromaVectorStore(settings.chroma_dir)
            )
        github = github or GitHubClient(settings.github_token)
        retriever = HybridRetriever(store)
        indexer = RepoIndexer(settings, store, retriever, github)
        reviews = ReviewRepository(settings.db_path)

        def agent_factory() -> ReviewAgent:
            if anthropic_client is None:
                raise ConfigError("ANTHROPIC_API_KEY is not configured on the server.")
            return ReviewAgent(anthropic_client, settings, retriever, indexer)

        service = ReviewService(settings, reviews, github, agent_factory)
        return cls(settings, reviews, github, store, retriever, indexer, service, anthropic_client)
