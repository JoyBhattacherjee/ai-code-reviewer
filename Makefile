.PHONY: install backend frontend demo test lint docker

install:
	cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
	cd frontend && npm install

backend:    ## API on :8000 (needs backend/.env)
	cd backend && .venv/bin/uvicorn app.main:create_app --factory --reload

frontend:   ## UI on :5173
	cd frontend && npm run dev

demo:       ## API with a canned Claude client — no API key needed
	cd backend && .venv/bin/python -m scripts.demo_server

test:
	cd backend && .venv/bin/pytest -q

lint:
	cd backend && .venv/bin/ruff check app tests

docker:
	docker compose up --build
