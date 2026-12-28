.DEFAULT_GOAL := help
.PHONY: help setup env dev down migrate seed test test-api test-web test-e2e lint format build audit

help: ## Show the available commands
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

env:
	@test -f .env || cp .env.example .env

setup: env ## Install host tools' dependencies and write lockfiles (needs uv and pnpm)
	cd apps/api && uv sync
	pnpm install

dev: env ## Start everything in Docker
	docker compose up --build

down: ## Stop the containers and keep the data
	docker compose down

migrate: ## Apply database migrations
	docker compose run --rm migrate

seed: ## Create the labelled demo account
	docker compose run --rm api python -m app.seed

test: test-api test-web ## All backend and frontend tests

test-api: env ## Backend tests in Docker, against a separate test database
	docker compose run --rm --build api pytest -p no:cacheprovider

test-web: ## Frontend unit tests
	pnpm -r test

test-e2e: ## Browser tests; needs 'make dev' running
	pnpm --filter web test:e2e

lint: ## Lint, format check and type check
	cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run mypy
	pnpm -r lint && pnpm -r typecheck

format: ## Format all code
	cd apps/api && uv run ruff check --fix . && uv run ruff format .
	pnpm format

build: ## Build production images
	docker build -t pineflow-api apps/api
	docker build -t pineflow-web -f apps/web/Dockerfile .

audit: ## Scan dependencies for known vulnerabilities
	cd apps/api && uv run pip-audit
	pnpm audit --prod
