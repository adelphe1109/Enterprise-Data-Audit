.PHONY: up down logs ps migrate revision shell test lint fmt

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f api

ps:
	docker compose ps

migrate:
	docker compose exec api alembic upgrade head

revision:
	@read -p "Message de migration : " msg; \
	docker compose exec api alembic revision --autogenerate -m "$$msg"

shell:
	docker compose exec api python

test:
	docker compose exec api pytest -q

lint:
	docker compose exec api ruff check .

fmt:
	docker compose exec api ruff format .