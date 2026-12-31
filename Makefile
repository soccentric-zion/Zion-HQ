# Zion-HQ — top-level entry point.
# Wraps: docker compose (Postgres/MinIO/Redis), the Python venv (api +
# agent-gateway), and the Vue frontend. See IMPLEMENTATION_PLAN.md §0.

.DEFAULT_GOAL := all

SHELL := /bin/bash
CURDIR := $(shell pwd)
VENV := $(CURDIR)/.venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
COMPOSE := docker compose -f infra/docker-compose.yml -p zionhq
RUN_DIR := $(CURDIR)/.run

DATABASE_URL ?= postgresql+asyncpg://zionhq:zionhq@localhost:5432/zionhq
TEST_DATABASE_URL ?= postgresql+asyncpg://zionhq:zionhq@localhost:5432/zionhq_test
S3_ENDPOINT_URL ?= http://localhost:9000
# Upload and download URLs are signed for this address: devices must reach it.
S3_PUBLIC_ENDPOINT_URL ?= http://$(firstword $(shell hostname -I) localhost):9000

.PHONY: help doctor install db-up db-down migrate seed run stop logs test test-api test-gateway test-web lint lint-api lint-gateway lint-web build clean



doctor: ## check prerequisites (docker, python3, node)
	@command -v docker >/dev/null || { echo "docker not found"; exit 1; }
	@command -v python3 >/dev/null || { echo "python3 not found"; exit 1; }
	@command -v node >/dev/null || { echo "node not found"; exit 1; }
	@echo "all prerequisites found"

$(VENV)/bin/activate:
	python3 -m venv $(VENV)

install: $(VENV)/bin/activate ## create venv, install api/agent-gateway/web deps
	$(PIP) install --quiet --upgrade pip
	$(PIP) install --quiet -e ./api[dev] -e ./agent-gateway[dev]
	cd web && npm install

db-up: ## start Postgres/MinIO/Redis (docker compose)
	$(COMPOSE) up -d
	@echo "waiting for postgres..."
	@until docker exec $$($(COMPOSE) ps -q postgres) pg_isready -U zionhq >/dev/null 2>&1; do sleep 1; done
	@docker exec $$($(COMPOSE) ps -q postgres) psql -U zionhq -d zionhq -tc \
		"SELECT 1 FROM pg_database WHERE datname='zionhq_test'" | grep -q 1 || \
		docker exec $$($(COMPOSE) ps -q postgres) createdb -U zionhq zionhq_test
	@echo "waiting for minio..."
	@until $(COMPOSE) exec -T minio curl -fsS http://127.0.0.1:9000/minio/health/live >/dev/null 2>&1; do sleep 1; done
	@$(COMPOSE) exec -T -e MC_HOST_local=http://zionhq:zionhq-dev-secret@127.0.0.1:9000 minio \
		mc mb --ignore-existing local/zionhq
	@echo "waiting for keycloak (can take ~30s on first boot)..."
	@until curl -sf http://localhost:8081/realms/zionhq/.well-known/openid-configuration >/dev/null 2>&1; do sleep 2; done
	@echo "postgres, minio (bucket: zionhq), redis, keycloak (realm: zionhq) ready"

db-down: ## stop them (data persists in docker volumes)
	$(COMPOSE) down

migrate: ## alembic upgrade head
	ZIONHQ_DATABASE_URL=$(DATABASE_URL) $(VENV)/bin/alembic upgrade head

seed:
	@test -n "$(EMAIL)" || { echo "usage: make seed EMAIL=you@example.com"; exit 1; }
	cd api && ZIONHQ_DATABASE_URL=$(DATABASE_URL) $(PY) -m scripts.seed_dev --email $(EMAIL)

# Each service is launched as `(cd dir && exec env VARS nohup cmd) &` --
# the `exec` makes the subshell replace its own process image with the
# final command instead of forking a child for it, so `$!` (captured right
# after) is the PID of the actual long-running server, not a wrapper shell.
# Without this, `make stop` kills the wrapper and orphans the real process.
run: db-up migrate ## start db + api + agent-gateway + web in the background
	@mkdir -p $(RUN_DIR)
	@echo "starting api, agent-gateway, web..."
	@(cd api && exec env ZIONHQ_DATABASE_URL=$(DATABASE_URL) ZIONHQ_S3_ENDPOINT_URL=$(S3_ENDPOINT_URL) \
		ZIONHQ_S3_PUBLIC_ENDPOINT_URL=$(S3_PUBLIC_ENDPOINT_URL) \
		ZIONHQ_OIDC_ISSUER=http://$$(hostname -I | awk '{print $$1}'):8081/realms/zionhq \
		nohup $(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > $(RUN_DIR)/api.log 2>&1) & echo $$! > $(RUN_DIR)/api.pid
	@(cd agent-gateway && exec env ZIONHQ_DATABASE_URL=$(DATABASE_URL) ZIONHQ_S3_ENDPOINT_URL=$(S3_ENDPOINT_URL) \
		ZIONHQ_S3_PUBLIC_ENDPOINT_URL=$(S3_PUBLIC_ENDPOINT_URL) \
		nohup $(PY) -m gateway.server > $(RUN_DIR)/gateway.log 2>&1) & echo $$! > $(RUN_DIR)/gateway.pid
	@(cd web && exec nohup ./node_modules/.bin/vite --host 0.0.0.0 --port 5173 > $(RUN_DIR)/web.log 2>&1) & echo $$! > $(RUN_DIR)/web.pid
	@sleep 1
	@LAN_IP=$$(hostname -I 2>/dev/null | awk '{print $$1}'); \
	echo "web:      http://$$LAN_IP:5173   (use this on every device, including this host --"; \
	echo "                                  login redirects always go to the LAN IP, so mixing"; \
	echo "                                  it with http://localhost:5173 splits your session"; \
	echo "                                  cookie across two origins)"; \
	echo "api:      http://$$LAN_IP:8000"; \
	echo "keycloak: http://$$LAN_IP:8081/admin  (admin/admin)"; \
	echo "gateway:  $$LAN_IP:50051 (gRPC)"; \
	echo ""; \
	echo "login:    admin@example.com / devpassword"; \
	echo "          (first time: make seed EMAIL=admin@example.com to pre-invite it as admin)"; \
	echo ""; \
	echo "logs:     make logs   |   stop:  make stop"

stop: ## stop everything 'make run' started
	-@for f in $(RUN_DIR)/*.pid; do [ -f "$$f" ] && kill $$(cat "$$f") 2>/dev/null; rm -f "$$f"; done
	@echo "background services stopped (db left running -- 'make db-down' to stop it too)"

logs: ## tail logs for the background services
	@tail -n 100 -f $(RUN_DIR)/api.log $(RUN_DIR)/gateway.log $(RUN_DIR)/web.log

.PHONY: proto
proto: ## regenerate agent-gateway/zionhq from proto/zionhq/agent.proto
	$(PY) -m grpc_tools.protoc -Iproto --python_out=agent-gateway --pyi_out=agent-gateway \
		--grpc_python_out=agent-gateway zionhq/agent.proto

test: test-api test-gateway test-web ## run api + agent-gateway + web test suites

test-api:
	cd api && ZIONHQ_TEST_DATABASE_URL=$(TEST_DATABASE_URL) ZIONHQ_S3_ENDPOINT_URL=$(S3_ENDPOINT_URL) \
		$(VENV)/bin/python -m pytest -q

test-gateway:
	cd agent-gateway && ZIONHQ_TEST_DATABASE_URL=$(TEST_DATABASE_URL) ZIONHQ_S3_ENDPOINT_URL=$(S3_ENDPOINT_URL) \
		$(VENV)/bin/python -m pytest -q

test-web:
	cd web && npx vitest run

lint: lint-api lint-gateway lint-web ## run ruff (api, agent-gateway) + eslint/oxlint (web)

lint-api:
	$(VENV)/bin/ruff check api

lint-gateway:
	$(VENV)/bin/ruff check agent-gateway

lint-web:
	cd web && npm run lint && npx vue-tsc --noEmit

build: docker-build ## Build web frontend + backend images (Docker — fleet default)

clean: ## remove venv, node_modules, caches, dist, run logs
	rm -rf $(VENV) $(RUN_DIR) web/node_modules web/dist web/.eslintcache
	find . -name __pycache__ -o -name "*.egg-info" -o -name .ruff_cache -o -name .pytest_cache | xargs rm -rf

# ── Docker (fleet-standard build) ────────────────────────────────────────────
# `make build` produces the production container images. See docker/.

.PHONY: docker-build docker-build-backend docker-build-web

IMAGE_HQ := zionhq

docker-build: docker-build-backend docker-build-web ## Build backend + web Docker images
docker-build-backend:
	$(MAKE) -C docker build IMAGE=$(IMAGE_HQ)
docker-build-web:
	$(MAKE) -C docker build-web IMAGE=$(IMAGE_HQ)

# ── Deployment (docker/docker-compose.yml, see docs/DEPLOYMENT.md) ───────────
.PHONY: deploy-init deploy-up deploy-down deploy-logs deploy-ps deploy-reload deploy-backup smoke
deploy-init deploy-up deploy-down deploy-logs deploy-ps deploy-reload deploy-backup: deploy-%:
	$(MAKE) -C docker $*
deploy-init: ## Write docker/.env and trial certificates (HOST=... ADMIN_EMAIL=...)
deploy-up: ## Build and start the production stack, wait until healthy
deploy-down: ## Stop the production stack (data is kept)
deploy-reload: ## Make the proxy use renewed certificates
deploy-backup: ## Back up databases and stored files to docker/backups
smoke: ## Start a throwaway production stack, sign in, pair a device, upload
	$(MAKE) -C docker smoke

# ── Help ──────────────────────────────────────────────────────────────────────
# Targets are self-documenting: text after `## ` on a target line is picked up
# by `make help` automatically, so the listing can never drift from the rules.
.PHONY: help
help: ## Show this help
	@printf '\n  \033[1m%s\033[0m\n' 'Zion-HQ'
	@printf '  Usage: make <target> [VAR=value ...]\n'
	@printf '\n'
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z0-9_.\/-]+:.*?## / { printf "    \033[36m%-24s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@printf '\n'

# Default target: Docker build
all: build

# Host prerequisites. Never uses sudo: Docker must already be installed and
# the current user must be in the docker group. Everything else (buildx,
# emulation, toolchains) is fetched through Docker into $$HOME.
.PHONY: setup docker-install
setup: docker-install ## Prepare host: Docker access, buildx, emulation (no sudo)
	@docker buildx version >/dev/null 2>&1 || { \
		echo "Installing docker buildx plugin into $$HOME/.docker/cli-plugins..."; \
		mkdir -p "$$HOME/.docker/cli-plugins" && \
		c=$$(docker create docker/buildx-bin /buildx) && \
		docker cp "$$c:/buildx" "$$HOME/.docker/cli-plugins/docker-buildx" && \
		docker rm "$$c" >/dev/null; }
	@echo "Host is ready."

docker-install: ## Verify Docker is installed and usable without sudo
	@command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker is not installed. Ask an admin to install it and add $$(id -un) to the docker group."; exit 1; }
	@docker info >/dev/null 2>&1 || { echo "ERROR: cannot reach the Docker daemon as $$(id -un). Add this user to the docker group."; exit 1; }

# Tests and lint in a container (no host Python/Node needed, no sudo).
.PHONY: docker-test docker-lint ci-image
ci-image: docker-install ## Build the test/lint container (docker/ci.Dockerfile)
	@docker image inspect zionhq-ci >/dev/null 2>&1 || docker build -t zionhq-ci -f docker/ci.Dockerfile docker

TEST_NET := zionhq-test

docker-test: ci-image ## Run make install && make test in a container, with throwaway Postgres + MinIO
	@docker rm -f $(TEST_NET)-pg $(TEST_NET)-minio >/dev/null 2>&1; docker network rm $(TEST_NET) >/dev/null 2>&1; true
	docker network create $(TEST_NET)
	docker run -d --name $(TEST_NET)-pg --network $(TEST_NET) -e POSTGRES_USER=zionhq -e POSTGRES_PASSWORD=zionhq -e POSTGRES_DB=zionhq_test postgres:16.16-alpine
	docker run -d --name $(TEST_NET)-minio --network $(TEST_NET) -e MINIO_ROOT_USER=zionhq -e MINIO_ROOT_PASSWORD=zionhq-dev-secret bitnamilegacy/minio@sha256:451fe6858cb770cc9d0e77ba811ce287420f781c7c1b806a386f6896471a349c
	@rc=0; i=0; \
	until docker logs $(TEST_NET)-minio 2>&1 | grep -q "MinIO setup finished" && \
	      docker exec $(TEST_NET)-pg pg_isready -h 127.0.0.1 -U zionhq >/dev/null 2>&1 && \
	      docker exec $(TEST_NET)-minio mc alias set t http://127.0.0.1:9000 zionhq zionhq-dev-secret >/dev/null 2>&1; do \
		i=$$((i+1)); [ $$i -lt 60 ] || { echo "ERROR: Postgres/MinIO not ready"; rc=1; break; }; sleep 1; done; \
	[ $$rc -ne 0 ] || docker exec $(TEST_NET)-minio mc mb -p t/zionhq || rc=$$?; \
	[ $$rc -ne 0 ] || docker run --rm --network $(TEST_NET) -u $$(id -u):$$(id -g) -e HOME=/tmp -e npm_config_cache=/tmp/.npm -v $(CURDIR):$(CURDIR) -w $(CURDIR) zionhq-ci sh -c 'make install && make test TEST_DATABASE_URL=postgresql+asyncpg://zionhq:zionhq@$(TEST_NET)-pg:5432/zionhq_test S3_ENDPOINT_URL=http://$(TEST_NET)-minio:9000' || rc=$$?; \
	docker rm -f $(TEST_NET)-pg $(TEST_NET)-minio >/dev/null; docker network rm $(TEST_NET) >/dev/null; exit $$rc

docker-lint: ci-image ## Run make install && make lint inside a container
	docker run --rm -u $$(id -u):$$(id -g) -e HOME=/tmp -e npm_config_cache=/tmp/.npm -v $(CURDIR):$(CURDIR) -w $(CURDIR) zionhq-ci sh -c 'make install && make lint'

# Standard fleet target: run the same stages as .basecamp.yml locally.
.PHONY: ci
ci: ## Run the Basecamp pipeline stages locally (setup, build, test, lint)
	@./bootstrap.sh
