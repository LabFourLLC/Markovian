.PHONY: up down logs test test-api test-web lint-api check build ps

up:
	docker compose --env-file .env up --build

down:
	docker compose down

logs:
	docker compose logs -f

ps:
	docker compose ps

build:
	docker compose build

test-api:
	cd apps/api && uv run pytest

test-web:
	cd apps/web && npm run typecheck && npm run build

lint-api:
	cd apps/api && uv run ruff check control_center tests alembic

test: test-api

check: test-api test-web lint-api
