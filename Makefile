# Azra SolarOps developer commands. Run `make help`.
.DEFAULT_GOAL := help
WEB := apps/web

.PHONY: help setup env deps api web lint format typecheck test test-integration web-check check up down logs migrate platform-admin worker monitor backup restore-drill

help: ## Show available commands
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

env: ## Create .env from .env.example if missing
	@test -f .env || cp .env.example .env

setup: env ## Install Python and web dependencies
	uv sync
	cd $(WEB) && npm ci

deps: ## Start PostgreSQL, Redis and Mailpit (needed by the API and its tests)
	docker compose up -d --wait postgres redis mailpit

api: ## Run the API with auto-reload on :8000 (needs postgres + redis)
	uv run alembic upgrade head
	uv run uvicorn azra_api.main:app --reload --app-dir apps/api --port 8000

REDIS_URL ?= redis://localhost:6379/0

worker: ## Run the background worker that renders document packages (needs redis)
	uv run rq worker documents --url "$(REDIS_URL)"

web: ## Run the Vite dev server on :5173
	cd $(WEB) && npm run dev

lint: ## Lint Python and web code
	uv run ruff check .
	cd $(WEB) && npm run lint

format: ## Auto-format Python and web code
	uv run ruff check --fix .
	uv run ruff format .
	cd $(WEB) && npm run format

typecheck: ## Strict type checks (mypy + tsc)
	uv run mypy
	cd $(WEB) && npm run typecheck

test: ## Unit and API tests (Python needs `make deps` first) + web tests
	uv run pytest
	cd $(WEB) && npm test

test-integration: ## Integration tests against running PostgreSQL + Redis
	uv run pytest -m integration

web-check: ## Web format check and production build
	cd $(WEB) && npm run format:check && npm run build

check: ## Everything CI runs except Docker (run `make deps` first)
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest
	cd $(WEB) && npm run lint && npm run format:check && npm run typecheck && npm test && npm run build

up: env ## Build and start the full stack with Docker Compose
	docker compose up --build -d --wait
	@echo "Web: http://localhost:8080   API: http://localhost:8000/api/v1/health"

down: ## Stop the stack (data volumes kept)
	docker compose down

logs: ## Follow stack logs
	docker compose logs -f

migrate: ## Apply database migrations
	uv run alembic upgrade head

platform-admin: ## Grant platform admin (rules administration) to a signed-up user: make platform-admin EMAIL=...
	@test -n "$(EMAIL)" || (echo "Usage: make platform-admin EMAIL=person@example.com" && exit 1)
	uv run python -m azra_api.cli grant-platform-admin "$(EMAIL)"

monitor: ## Run the monitoring checks once and email alerts (schedule every 5 minutes)
	uv run python -m azra_api.cli monitor

backup: ## Back up the database and stored files to BACKUP_DIR (keeps BACKUP_RETENTION_DAYS)
	PG_DUMP_COMMAND="docker compose exec -T postgres pg_dump" uv run python -m azra_api.cli backup

restore-drill: ## Back up, restore into a scratch database, verify everything, write a report
	PG_DUMP_COMMAND="docker compose exec -T postgres pg_dump" \
	PG_RESTORE_COMMAND="docker compose exec -T postgres pg_restore" \
	uv run python -m azra_api.cli restore-drill
