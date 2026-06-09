.PHONY: up down logs init test shell

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f worker api

init:
	docker compose exec api python scripts/init_db.py

test:
	docker compose exec api pytest tests/ -v

shell:
	docker compose exec api bash
