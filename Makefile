.PHONY: install lock dev web api worker test test-python test-web lint typecheck build

install:
	pnpm install --frozen-lockfile
	uv sync --frozen --no-editable

lock:
	pnpm install --lockfile-only --frozen-lockfile
	uv lock --check

dev:
	pnpm dev

web:
	pnpm --filter @geneprot/web dev

api:
	uv run geneprot-api

worker:
	uv run geneprot-worker

test: test-python test-web

test-python:
	uv run pytest

test-web:
	pnpm test

lint:
	uv run ruff check services packages
	pnpm lint

typecheck:
	pnpm typecheck

build:
	pnpm build
