# Contrato de ejecución de la prueba (ver docs/enunciado/readme.md).
# Cada objetivo delega en `python -m retail` o en docker compose; aquí no hay lógica.
# Nuestros servicios viven en compose.app.yaml; el docker-compose.yaml del kit solo levanta origen y Kafka.

# .env fills in what the environment does not set: a value already in the environment wins (the evaluator
# passes its own SOURCE_BASE_URL and Kafka address). `include .env` would do the opposite.
ifneq (,$(wildcard .env))
$(foreach k,$(shell sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' .env),$(if $(filter environment%,$(origin $(k))),,$(eval $(k) := $(shell sed -n 's/^$(k)=//p' .env | tail -n 1))))
endif
export

APP := docker compose -f compose.app.yaml
KEY := $(if $(SNOWFLAKE_PRIVATE_KEY_PATH),$(SNOWFLAKE_PRIVATE_KEY_PATH),./secrets/rsa_key.p8)

.PHONY: reconcile check-key help source deploy run-day backfill stream test api web mcp stop selfcheck load-test hooks dev-test e2e

# Sin esta guardia Docker crearía un directorio en lugar del fichero de clave al montarlo.
check-key:
	@test -f "$(KEY)" || (echo "Falta la clave privada de Snowflake: $(KEY) (ver setup/snowflake_setup.sql y .env.example)"; exit 2)

help:
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

source: ## Levanta el sistema origen (localhost:3001) y Kafka (localhost:19092)
	docker compose up -d --build redpanda source-system

deploy: check-key ## Crea o actualiza tus objetos en Snowflake (idempotente)
	$(APP) run --rm --build job deploy

run-day: check-key ## make run-day DATE=YYYY-MM-DD -> integra lo publicado hasta DATE (incluido)
	@test -n "$(DATE)" || (echo "Uso: make run-day DATE=YYYY-MM-DD"; exit 2)
	$(APP) run --rm --build job run-day --date $(DATE)

backfill: check-key ## make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD
	@test -n "$(FROM)" -a -n "$(TO)" || (echo "Uso: make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD"; exit 2)
	$(APP) run --rm --build job backfill --from $(FROM) --to $(TO)

stream: ## Arranca tu procesamiento de eventos en segundo plano y devuelve el control
	$(APP) up -d --build stream

test: ## Tus tests (unitarios, de contrato, de arquitectura), en contenedor y sin Snowflake
	$(APP) run --rm --build test

api: check-key ## Levanta tu API en :5000 en segundo plano y devuelve el control
	$(APP) up -d --build --wait api

web: ## Levanta tu dashboard en :8080 en segundo plano y devuelve el control
	$(APP) up -d --build --wait web

mcp: check-key ## (Opcional) Arranca tu servidor MCP en :7000 en segundo plano
	$(APP) up -d --build --wait mcp

stop: ## Para la API, el dashboard, el procesamiento de eventos y el MCP
	$(APP) --profile jobs down --remove-orphans

selfcheck: ## Comprueba que podemos leer tu vista, tu topic y tu API (API=... KAFKA=...)
	python -m pip install -q -r selfcheck/requirements.txt
	python selfcheck/selfcheck.py $(if $(API),--api $(API),) $(if $(KAFKA),--kafka $(KAFKA),)

load-test: ## Lanza el test de carga k6 contra tu API (TARGET_URL=http://host.docker.internal:5000)
	docker compose --profile test run --rm load-test

reconcile: check-key ## Compara la vista con sales.enriched y los totales de control (solo lectura)
	$(APP) run --rm --build job reconcile

hooks: ## Activa los hooks de git del repo (commits convencionales)
	git config core.hooksPath .githooks

e2e: ## (Mueve el reloj del origen) Prueba de extremo a extremo con su propio kit: ARGS="--dry-run" para solo imprimir
	scripts/e2e.sh $(ARGS)

dev-test: ## Tests, arquitectura y lint en el host con uv (desarrollo)
	uv run pytest -q && uv run lint-imports && uv run ruff check . && uv run ruff format --check .
