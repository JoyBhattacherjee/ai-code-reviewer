# CLAUDE.md — handoff notes for AI-assisted work on this repo

## What this is
**AI Code Reviewer**: FastAPI backend + React (Vite, plain JS/JSX) frontend. A Claude tool-use agent reviews pull
requests with hybrid RAG (Chroma dense + BM25, fused by RRF) over an indexed copy of the repo. See `README.md` for
architecture, API and config.

## Commands
```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q                      # 24 tests (23 without chromadb installed: the Chroma test auto-skips)
.venv/bin/ruff check app tests
.venv/bin/uvicorn app.main:create_app --factory --reload
.venv/bin/python -m scripts.demo_server  # canned Claude, no API key; indexes backend/app as demo/code-reviewer
cd frontend && npm install && npm run dev   # proxies /api -> :8000
```

## Verification status (be honest about this when continuing)
Verified in the build session:
- Backend: full pytest suite green, ruff clean.
- Chroma store tested against a real local Chroma using a fake deterministic embedder (not the default ONNX model).
- Frontend: `npm run build` OK; the whole flow (sample diff → review → inline findings → feedback → history → repos)
  was driven in headless Chrome against `scripts.demo_server` with zero console errors.

NOT verified (no credentials / network in the sandbox) — check these first with real keys:
- Real Anthropic API calls. The agent is tested against a scripted fake of `client.messages.create`; the request shape
  (system blocks with `cache_control`, `tools`, `tool_choice`, `tool_result` with `is_error`) follows the Messages API
  but has not been exercised live. Model default is `claude-sonnet-5-5` (override with `CLAUDE_MODEL`).
- Real GitHub API calls (tested with `httpx.MockTransport` only), the webhook with a real GitHub delivery,
  and Chroma's default embedding model download.
- `docker compose up --build` (Dockerfiles written, never built).

## Architecture map
- `app/agent/reviewer.py` — the loop. Blocks from the SDK are converted to plain dicts before being re-sent.
  Step N == `agent_max_steps` (or RAG inactive) forces `tool_choice={"type":"tool","name":"submit_review"}`.
  `_finalize` filters/snap-lines/dedupes/sorts. All tool errors go back to the model as `tool_result(is_error=True)`.
- `app/services/diff_parser.py` — hunk bodies are consumed using `@@` counts (so a removed line `-- x` isn't mistaken
  for a `---` header). `render_diff_for_prompt` puts NEW-file line numbers in the margin: the contract for `finding.line`.
- `app/rag/` — `chunker.py` (ast for Python, line windows otherwise), `vector_store.py` (Chroma + in-memory),
  `retriever.py` (RRF), `indexer.py` (zipball → disk cache + vectors; zip-slip guarded).
- `app/container.py` — single wiring point; tests pass a fake Anthropic client and `InMemoryVectorStore` via `Container.build`.
- Reviews run in FastAPI `BackgroundTasks` (threadpool); the UI polls `GET /api/reviews/{id}` every 1.2s while queued/running.
  On startup, reviews left queued/running are marked failed.

## Conventions / gotchas
- Python 3.11+, type hints everywhere, ruff (line length 140). Pydantic v2 models in `schemas.py`.
- `InMemoryVectorStore` is lexical only — use Chroma for semantic behaviour; don't write semantic assertions against it.
- Chroma ≥ 1.x requires custom embedding functions to subclass `chromadb.EmbeddingFunction`.
- Anthropic has no embeddings API; the default is Chroma's bundled ONNX MiniLM. Voyage AI is the usual alternative.
- Frontend: no router/state libs on purpose (tiny hash router in `lib.jsx`, hooks for polling). Icons: `lucide-react`.
  CSS is one file with design tokens at the top; severity colours come from `[data-sev]` → `--sc`.
- Don't use `tone-*` CSS classes on layout elements — they carry badge background/border (a timeline bug came from this).

## Good next tasks
1. Run against a real API key + a real repo; tune prompts in `agent/prompts.py` using 👍/👎 data.
2. Eval harness: replay merged PRs, compare to human review comments (precision/recall) — put in `backend/evals/`.
3. Reranking step; tree-sitter chunking for JS/TS/Go; incremental re-index on merge.
4. SSE streaming instead of polling; durable queue for jobs; auth.
