# Voice ERP kit — shortcuts. `make help` lists them.
.DEFAULT_GOAL := help
COMPOSE := docker compose
API_PORT ?= $(or $(shell grep -E '^API_PORT=' .env 2>/dev/null | cut -d= -f2),4000)
WEB_PORT ?= $(or $(shell grep -E '^WEB_PORT=' .env 2>/dev/null | cut -d= -f2),5173)

help: ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup: ## first run: checks, builds, starts everything in Docker (see SETUP.md)
	@COMPANY=$(COMPANY) ./scripts/setup.sh

up: ## start backend + ai + web in Docker (http://localhost:5173)
	$(COMPOSE) up -d --build
	@echo "→ http://localhost:$(WEB_PORT)   (logs: make logs)"

down: ## stop the containers (data is kept)
	$(COMPOSE) down

restart: ## restart after editing .env
	$(COMPOSE) up -d --force-recreate

logs: ## follow the logs of all services
	$(COMPOSE) logs -f --tail=100

ps: ## container status
	$(COMPOSE) ps

reset: ## reload the ERP from the data pack (wipes your changes; works for Docker and local)
	@curl -fsS -X POST http://localhost:$(API_PORT)/api/admin/reset && echo

plan: ## Le Régulateur: build the call queue for every short product
	@curl -fsS -X POST http://localhost:$(API_PORT)/api/shortages/plan -H 'x-actor: system' >/dev/null && echo "call queue ready → http://localhost:$(API_PORT)/api/calls?status=open"

prevision: ## La prévision: add the early supplier calls to the call queue (purchase sheet: /api/forecast/purchase-sheet)
	@curl -fsS -X POST http://localhost:$(API_PORT)/api/forecast/plan -H 'x-actor: system' >/dev/null && echo "early calls ready → http://localhost:$(API_PORT)/api/calls?status=open"

smoke-prevision: ## La prévision end-to-end check against the running ERP (RESETS the data before and after)
	@python3 apps/backend/tests/prevision_smoke.py http://localhost:$(API_PORT)

demo: ## reset the data, then build the call queue (run before each demo)
	@$(MAKE) -s reset && $(MAKE) -s plan

replay: ## Le Régulateur: replay the 10 test calls in text and check the ERP (RESETS the data). One or more: make replay S="3 7"
	@if $(COMPOSE) ps --status running ai 2>/dev/null | grep -q ai; then $(COMPOSE) exec -T ai python -m app.replay $(S); else cd apps/ai && uv run python -m app.replay $(S); fi

replay-commande: ## La prise de commande: replay the 10 inbound test calls in text and check the ERP (RESETS the data). One or more: make replay-commande S="3 7"
	@if $(COMPOSE) ps --status running ai 2>/dev/null | grep -q ai; then $(COMPOSE) exec -T ai python -m app.replay_commande $(S); else cd apps/ai && uv run python -m app.replay_commande $(S); fi

smoke-commande: ## La prise de commande: end-to-end check of the order desk's rules in the ERP (RESETS the data before and after)
	@python3 apps/backend/tests/intake_smoke.py http://localhost:$(API_PORT)

smoke-fiches: ## La fiche relation: records a call, applies checked operations, verifies the fiche (RESETS the data before and after)
	@python3 apps/backend/tests/fiches_smoke.py http://localhost:$(API_PORT)

smoke: ## Le Régulateur end-to-end check against the running ERP (RESETS the data before and after)
	@python3 apps/backend/tests/regulateur_smoke.py http://localhost:$(API_PORT)

rebuild: ## after adding a dependency (pyproject.toml or package.json changed)
	$(COMPOSE) build --no-cache && $(COMPOSE) up -d

clean: ## stop and delete the containers AND the database volume
	$(COMPOSE) down -v

offline: ## no internet: load the images from the USB stick (IMAGES=/path/to/voice-erp-kit-images-<arch>.tar or .tar.gz) and start
	@test -n "$(IMAGES)" || { echo "usage: make offline IMAGES=/path/to/voice-erp-kit-images-<arch>.tar"; exit 1; }
	@test -f "$(IMAGES)" || { echo "file not found: $(IMAGES)"; exit 1; }
	@test -f .env || cp .env.example .env
	docker load -i "$(IMAGES)"   # accepts .tar and .tar.gz
	$(COMPOSE) up -d --no-build
	@echo "→ http://localhost:$(WEB_PORT)"

local: ## run without Docker (uv + Node 22): installs then starts the 3 services
	@COMPANY=$(COMPANY) ./scripts/setup.sh --local

dev: ## run locally, already installed (live reload)
	@./scripts/dev.sh

chat: ## talk to the agent in the terminal
	@if $(COMPOSE) ps --status running ai 2>/dev/null | grep -q ai; then $(COMPOSE) exec ai python -m app.cli; else cd apps/ai && uv run python -m app.cli; fi

types: ## regenerate frontend types from the Python OpenAPI schemas (services running; needs Node + pnpm)
	@./scripts/gen-types.sh

test: ## AI service tests (offline: adapters, tools, mock); needs uv
	cd apps/ai && uv run pytest -q

check: ## frontend typecheck + design guards (needs Node + pnpm)
	pnpm --filter @kit/web typecheck && ./scripts/check-no-native-controls.sh

.PHONY: help setup up down restart logs ps reset rebuild clean offline local dev chat types test check replay replay-commande smoke-commande smoke-fiches
