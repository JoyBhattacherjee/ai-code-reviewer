# AI Code Reviewer

A pull-request review agent built on the **Claude API** with **hybrid RAG** over your repository.
Paste a diff or point it at a GitHub PR: it retrieves related code from an indexed copy of the repo,
verifies its assumptions with tools, and reports only findings it can back up — inline on the diff, with
severity, confidence, a suggested fix and citations.

**Stack:** Python 3.11+ · FastAPI · Anthropic SDK (tool use + prompt caching) · ChromaDB + BM25 · SQLite · React 18 + Vite

## Highlights

- **Agentic review loop** – Claude gets `search_codebase`, `read_file` and `submit_review` tools. The loop is bounded
  (the last step *forces* `submit_review`), validates the structured output and lets the model retry on schema errors.
- **Hybrid retrieval** – dense vectors (Chroma) + BM25 keyword search fused with Reciprocal Rank Fusion. Identifiers
  (`make_token`) match on keywords, intent ("where do we verify passwords") matches on embeddings.
- **Syntax-aware chunking** – Python is split on function/class boundaries with `ast`; everything else uses overlapping
  line windows that prefer blank-line breaks. Each chunk carries file path, symbol and exact line range.
- **Precise line anchoring** – the diff is rendered to the model with *new-file line numbers* in the margin. Returned
  line numbers are validated against the diff and snapped (or demoted to file-level) when off.
- **Quality filters** – low-confidence, off-diff and duplicate findings are dropped; results sorted by severity.
- **Human feedback loop** – 👍/👎 per finding, stored and aggregated (`/api/stats`) — the seed of an eval dataset.
- **GitHub integration** – fetch PRs, index repos from zipballs, post a review with inline comments back to the PR,
  and an HMAC-verified webhook that reviews PRs automatically.
- **Live agent trace** – the UI shows every retrieval and tool call as the review runs.

## Architecture

```
React (Vite)  ──/api──▶  FastAPI
                          ├─ routes: reviews · repos · webhooks · health/stats
                          ├─ ReviewService ── resolve input (PR URL | pasted diff) ── parse diff
                          │       │
                          │       ▼
                          │   ReviewAgent  (Claude Messages API, tool-use loop)
                          │       ├─ pre-fetch: retrieve chunks related to each changed file
                          │       ├─ tool: search_codebase ─▶ HybridRetriever (Chroma + BM25 → RRF)
                          │       ├─ tool: read_file       ─▶ RepoIndexer (cached snapshot on disk)
                          │       └─ tool: submit_review   ─▶ validate → filter → snap lines → sort
                          ├─ RepoIndexer: GitHub zipball → filter → chunk → embed → Chroma
                          ├─ ReviewRepository (SQLite): reviews, findings, feedback
                          └─ GitHubClient (httpx): PRs, diffs, archives, post review
```

## Quick start

### 0. Try it with no API key (demo mode)

```bash
make install
make demo         # API on :8000 with a scripted Claude client, indexes this repo's own source
make frontend     # UI on :5173  → "Load sample diff", pick demo/code-reviewer, Start review
```

### 1. Real mode

```bash
cp .env.example backend/.env       # set ANTHROPIC_API_KEY (and GITHUB_TOKEN for private repos)
make backend                       # http://localhost:8000  (docs at /docs)
make frontend                      # http://localhost:5173
```

1. **Repositories → Index repository** (`owner/name`) so the agent has code to retrieve.
2. **New review** → paste a diff or a PR URL → **Start review**.

Chroma's default embedding model (ONNX MiniLM) is downloaded on first use. To use another model, pass an
`embedding_function` to `ChromaVectorStore` in `container.py` (Anthropic has no embeddings endpoint; Voyage AI is the
recommended pairing).

### 2. Docker

```bash
cp .env.example .env && docker compose up --build     # UI on http://localhost:8080
```

### CLI

```bash
cd backend
python -m app.cli index owner/name
python -m app.cli review --pr https://github.com/owner/name/pull/123
python -m app.cli review --diff-file change.patch --repo owner/name
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | Required to run reviews |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | Model used by the agent |
| `AGENT_MAX_STEPS` | `10` | Tool-loop budget (last step forces submission) |
| `MIN_FINDING_CONFIDENCE` | `0.5` | Findings below this are dropped |
| `GITHUB_TOKEN` | – | Private repos, rate limits, posting reviews |
| `GITHUB_WEBHOOK_SECRET` | – | Enables `/api/webhooks/github` |
| `VECTOR_BACKEND` | `chroma` | `chroma` (persistent) or `memory` (lexical, for tests/dev) |
| `DATA_DIR` | `./data` | SQLite DB, Chroma store, cached repo snapshots |
| `MAX_DIFF_CHARS` | `120000` | Diffs beyond this are truncated (the model is told) |

## API

| Method & path | Description |
|---|---|
| `POST /api/reviews` | Queue a review `{pr_url \| diff, title?, repo?, use_rag?, post_to_github?}` → `202` |
| `GET /api/reviews` · `GET /api/reviews/{id}` | List / fetch (poll for status + live events) |
| `PUT /api/reviews/{id}/findings/{i}/feedback` | `{vote: "up" \| "down" \| null}` |
| `DELETE /api/reviews/{id}` | Delete |
| `GET /api/repos` · `POST /api/repos/index` · `DELETE /api/repos/{owner}/{name}` | Manage indexed repos |
| `POST /api/webhooks/github` | GitHub `pull_request` events (HMAC verified) |
| `GET /api/health` · `GET /api/stats` | Status and aggregate stats |

Interactive docs: `http://localhost:8000/docs`.

### GitHub webhook

Payload URL `https://<host>/api/webhooks/github`, content type `application/json`, secret = `GITHUB_WEBHOOK_SECRET`,
event **Pull requests**. Opened / synchronized / reopened / ready-for-review PRs are reviewed and the result is posted
back as a PR review. Index the repo first to get RAG-backed reviews.

## Project layout

```
backend/
  app/
    main.py · config.py · container.py · schemas.py · errors.py · cli.py
    api/routes/       reviews · repos · webhooks · health
    agent/            reviewer.py (tool loop) · prompts.py · tools.py
    rag/              chunker · vector_store · bm25 · retriever · indexer · text_utils
    services/         diff_parser · review_service
    integrations/     github_client
    storage/          reviews (SQLite)
  scripts/demo_server.py      canned-Claude server for demos / UI work
  tests/                      pytest (agent loop, RAG, diff parser, GitHub client, API, Chroma)
frontend/src/
  pages/        NewReview · ReviewDetail · History · Repos
  components/   DiffViewer · FindingCard · AgentTimeline · RichText · Sidebar · ui
```

## Testing

```bash
make test     # backend: pytest (Claude is replaced by a scripted fake; GitHub by httpx.MockTransport)
make lint     # ruff
```

The agent test suite checks the real tool loop: tool dispatch, `tool_result` pairing, forced submission, schema-error
retries, step-budget exhaustion, confidence/off-diff/duplicate filtering and line snapping.

## Roadmap ideas

- **Evals**: replay merged PRs, compare findings to human review comments (precision/recall), track 👍/👎 over time.
- Reranking (cross-encoder or a cheap Claude pass) before findings reach the main model.
- Tree-sitter chunking for non-Python languages; incremental re-indexing on merge.
- Streaming progress over SSE instead of polling; a durable job queue (RQ/Arq) instead of FastAPI background tasks.
- Auth + per-user repos; resolve/dismiss findings; "re-review on push" diffing.

## Security notes

- Webhook payloads are authenticated with constant-time HMAC-SHA256 comparison.
- Zip archives are extracted in memory with a path-traversal guard; `read_file` is confined to the indexed snapshot.
- Secrets live in environment variables; nothing sensitive is logged.
- Review content and repository code are sent to the Anthropic API — don't point this at code you can't share with it.
