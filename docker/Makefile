# Zion-HQ — Docker build/run helpers.
#
# Targets:
#   build           build the api+gateway runtime image
#   build-web       build the web frontend image
#   init            write docker/.env and trial certificates
#   up              bring up the full stack (compose) and wait until healthy
#   down            tear down the stack
#   logs            tail stack logs
#   ps              show stack status
#   reload          make the proxy use renewed certificates
#   backup          back up databases and stored files (see restore.sh)
#   smoke           start a throwaway copy of the stack and use it
#   clean           remove built images
#
# Stateful deps (postgres/redis/minio/keycloak) come from infra/docker-compose.yml
# during local dev; docker-compose.yml in this dir is the full production stack.

IMAGE      ?= zionhq
TAG        ?= latest

# Resolve this docker/ directory and the repo root from the Makefile's own
# location, so the targets work no matter where make is invoked from (make -C
# docker from the repo root, or make -f docker/Makefile from an IDE).
DOCKER_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
HQ_ROOT    := $(patsubst %/,%,$(dir $(DOCKER_DIR)))
COMPOSE    := docker compose -f $(DOCKER_DIR)/docker-compose.yml --env-file $(DOCKER_DIR)/.env

.PHONY: build build-web init up down logs ps reload backup smoke clean

build: ## Build the API + agent-gateway runtime image
	docker build -f $(DOCKER_DIR)/Dockerfile -t $(IMAGE)-backend:$(TAG) $(HQ_ROOT)

build-web: ## Build the web frontend image
	docker build -f $(DOCKER_DIR)/Dockerfile.web -t $(IMAGE)-web:$(TAG) $(HQ_ROOT)

init: ## Write docker/.env and trial certificates (HOST=... ADMIN_EMAIL=...)
	@test -n "$(HOST)" && test -n "$(ADMIN_EMAIL)" || { echo "usage: make deploy-init HOST=hq.example.com ADMIN_EMAIL=you@example.com"; exit 1; }
	$(DOCKER_DIR)/make-env.sh "$(HOST)" "$(ADMIN_EMAIL)"
	$(DOCKER_DIR)/make-certs.sh "$(HOST)"

up: ## Bring up the full stack and wait until it is healthy
	$(COMPOSE) up -d --build --wait --wait-timeout 300

down: ## Stop the stack
	$(COMPOSE) down

logs: ## Tail stack logs
	$(COMPOSE) logs -f

ps: ## Show stack status
	$(COMPOSE) ps

reload: ## Make the proxy use renewed certificates
	$(COMPOSE) exec web nginx -s reload

backup: ## Back up databases and stored files to docker/backups
	$(DOCKER_DIR)/backup.sh

smoke: ## Start a throwaway copy of the stack, sign in, pair a device, upload
	$(DOCKER_DIR)/smoke/smoke.sh

clean: ## Remove built images
	docker rmi $(IMAGE)-backend:$(TAG) $(IMAGE)-web:$(TAG) 2>/dev/null || true
