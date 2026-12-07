.PHONY: up down logs test test-api test-web test-e2e lint-api check build ps backup-drill webhook-smoke suite-smoke eval eval-smoke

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

test-e2e:
	cd apps/web && npm run test:e2e

backup-drill:
	./scripts/backup_restore_drill.sh

webhook-smoke:
	@test -n "$(WEBHOOK_PUBLIC_BASE_URL)" || (echo "Set WEBHOOK_PUBLIC_BASE_URL" && exit 1)
	docker compose exec -T -e WEBHOOK_PUBLIC_BASE_URL="$(WEBHOOK_PUBLIC_BASE_URL)" api \
		python -m control_center.scripts.webhook_ingress_smoke

suite-smoke:
	cd apps/api && uv run python -m control_center.scripts.experiment_suite_smoke

eval-smoke:
	cd apps/api && uv run python -m control_center.scripts.eval_runner --self-test \
		--output ../../eval-results/self-test.json

eval:
	cd apps/api && uv run python -m control_center.scripts.eval_runner

lint-api:
	cd apps/api && uv run ruff check control_center tests alembic

test: test-api

check: test-api test-web lint-api
