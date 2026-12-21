# Plan: Retail Sales Lakehouse

Documento de trabajo. Fuente de verdad de decisiones, arquitectura y reparto de tareas entre agentes.
Las convenciones operativas están en [`AGENTS.md`](../../AGENTS.md).

## 0. Supuestos pendientes de confirmar

Quedaron sin responder. Se asumen estos valores por defecto; cambiarlos antes de la Fase 1 es barato, después no.

| # | Decisión | Supuesto | Alternativa |
|---|---|---|---|
| S1 | Transformación silver/gold | **dbt-core + dbt-snowflake** | SQL versionado + runner propio |
| S2 | Frontend | **React + Vite + TypeScript** | Vue 3 |
| S3 | Infra local | **Docker Compose, una imagen Python + imagen web (nginx)** | Híbrido con venv en host |
| S4 | Alcance | **Núcleo sólido, sin MCP** | Núcleo + MCP |
| S5 | Agente CLI para `hc run` | **`pi` (confirmado)** | `claude` u otro |

## 1. Hallazgos del origen (datos de desarrollo)

Medidos sobre `source-system/data`. **El dataset de evaluación es otro**: ninguna regla puede depender de fechas, tiendas ni SKUs concretos. Cada hallazgo es una regla de dominio con su test.

| Hallazgo | Medida | Regla |
|---|---|---|
| Mensajes con JSON truncado en `pos-a.tickets` | 11 | Rechazar con motivo (`MALFORMED_JSON`), nunca abortar el lote |
| Mensajes `HEARTBEAT` (sin `ticket_id`) | 3 | Ignorar (`NOT_A_TICKET`) |
| `schema-version` 1, 2 y 3 en cabeceras | 21k / 58k / 85k | Parser tolerante a campos ausentes (`channel`, `original_ticket_id`) |
| Importes como `float` o `string` en el mismo topic | 51 % strings | Normalizar siempre a `Decimal` |
| Mismo ticket reentregado (misma `version`) | ~2.400 tickets | Deduplicar por (`ticket_id`, `line_no`) |
| `version` 2 corrige precios (nunca cambia nº de líneas) | 360 msgs | Gana la mayor `version`; empate → mayor `exported_at`. Republicar en `sales.enriched` con la misma clave |
| Líneas con `qty = 0` | 1.279 (pos-a) / 640 (pos-b) | Excluir de la vista; contarlas en DQ |
| Devoluciones: `ticket_type=RETURN`, qty e importes negativos, `original_ticket_id` (a veces `PRE-…`, previo al periodo) | 7.187 tickets | `LINE_TYPE=RETURN`, valores en positivo. No exigir que exista el ticket original |
| `ts` en UTC distinto del día local de la tienda | 11 % de msgs | `BUSINESS_DATE` = fecha de `ts` en la zona horaria de la tienda |
| `channel` solo existe desde el 2026-10-07 (click & collect) | 13 % `ONLINE` | Ausente → `STORE`. El pedido online se fecha en el día local de la tienda de recogida |
| pos-b CSV: `;`, decimales con coma o punto, hora local | 152.586 filas | Parseo robusto **por valor**, no por tienda ni por fecha |
| pos-b duplicados (`ticket_id`,`line_no`) | 2.361 | Deduplicar |
| pos-b: fila en fichero de otro día | 5.282 | El día de negocio sale de `local_datetime`, no del nombre del fichero |
| **pos-b v4.2 (changelog 2026-10-12): `gross_amount` y `net_amount` vienen intercambiados** desde el export del 10-12 (p. ej. `23.99;0.00;19.99;23.99;4.00`: la columna *gross* trae 19.99 y la *net* 23.99). Verificado en las 41 fechas: antes `gross = net + tax` en el 100 % de filas, desde el 10-12 `net = gross + tax` en el 100 %; ninguna fila ambigua salvo importes 0 | Detectar **por fila**, no por fecha (el dataset de evaluación puede mover el cambio): si `gross_col + tax == net_col` las columnas están cambiadas y el neto es `gross_col`. Ignorarlo infla las ventas ~20 % |
| Catálogo: ops `I`/`U`/`D`; `after: null` en `D`; sin `before`; `seq` **no** monótono | 18.308 / 2.672 / 41 | Ordenar por (`changed_at`, `seq`). `D` cierra la vigencia pero conserva el histórico |
| **Dimensión de llegada tardía:** 263 líneas (177 SKUs) se venden **antes** de que llegue el primer `I` de su SKU al catálogo (ej. vendido el 10-03 11:24, alta el 10-04 05:25). 0 ventas posteriores a un `D` en desarrollo | `product_at` es estricto (temporal), pero **la venta nunca se descarta**: antes del primer alta se usan los atributos del primer alta; tras un `D`, los de la última versión conocida. Solo se rechaza (`UNKNOWN_PRODUCT`) un SKU sin historia alguna. Lo mismo para tiendas (antes del primer snapshot → primera versión). Perder estas líneas descuadra los control totales |
| Rebajas (10-19) y nuevas familias `ABRIGOS`/`SOBRECAMISAS` (10-24) | cambios `U` | SCD2 de producto: familia y precio **vigentes en el momento de la venta** |
| Tiendas: snapshot diario; nueva tienda (10-16); nueva región `IBERIA-ESTE` (10-19); otro atributo cambia (10-28) | 3 tiendas cambian de región | SCD2 de tienda construido por diferencias entre snapshots |
| FX solo en días laborables; solo GBP y MXN; EUR implícito = 1 | 41 días | Tipo de cambio **as-of**: el último ≤ día de negocio. `net_eur = net_local / rate` |
| PII (`customer.email`, `loyalty_email`) | 30 % tickets | No cargarla en ningún nivel |
| Origen con caos: 5xx 2 %, 429 > 20 rps, latencia 20-120 ms | – | Reintentos con backoff, respetar `Retry-After`, ≤ 15 rps |
| Reloj simulado: el día D se publica cuando el reloj ≥ D+1 | – | `run-day DATE` integra todo lo publicado hasta DATE; nunca mover el reloj |
| `/v1/control-totals` por tienda y día, independiente del TPV | – | Test de reconciliación contra gold |

`discount` está resuelto: en pos-a `gross = qty·unit_price − discount` y `net = gross − tax`, así que `net_amount` **ya es neto de descuento**; se usa tal cual. Quedan por validar con control totals: `qty=0`, devoluciones y redondeo. La normalización de pos-b (separador decimal, intercambio de columnas) vive solo en SQL (silver); el dominio Python solo trata pos-a, que es lo que consume el stream.

## 2. Arquitectura

> **Actualización.** Este apartado recoge el diseño inicial (hexagonal ligero). La estructura final sigue siendo hexagonal ligera, con puertos como clases abstractas que la infraestructura hereda de forma explícita: `entrypoints > application > ports > domain` e `infrastructure` (antes `adapters`). Está descrita en `AGENTS.md`; lo de aquí abajo queda como registro de la decisión original.

### 2.1 Vista general

```mermaid
flowchart LR
    subgraph Origen
      H[API HTTP :3001]
      K[[Kafka]]
    end
    subgraph Python["Python (src/retail)"]
      ING[ingest CLI<br/>deploy / backfill / run-day]
      STR[stream]
      API[api :5000]
    end
    subgraph Snowflake
      B[(BRONZE)] --> SV[(SILVER)] --> G[(GOLD)]
    end
    H --> ING
    K --> ING --> B
    SV -. dbt .-> G
    K --> STR --> OUT[[sales.enriched]]
    H --> STR
    G --> API --> WEB[web :8080<br/>React + nginx]
```

El `stream` **no depende de Snowflake**: mantiene en memoria las dimensiones (catálogo desde el topic, tiendas y FX desde HTTP). Más robusto y más rápido que consultar el warehouse por mensaje.

### 2.2 Hexagonal ligero

```
src/retail/
  domain/        # reglas puras. Solo stdlib (dataclasses, decimal, zoneinfo)
  ports/         # typing.Protocol de I/O externo
  application/   # casos de uso. Solo conocen domain y ports
  infrastructure/      # snowflake/, source_http/, kafka/  (implementan ports)
  entrypoints/   # cli.py, stream.py, api.py. Componen y arrancan; sin lógica
  config.py      # única lectura de variables de entorno
```

Puertos (solo I/O externo que necesita un fake en tests):

| Puerto | Adaptador | Fake de test |
|---|---|---|
| `SourceClient` | HTTP del origen (reintentos, 429, sha256) | `FakeSource` |
| `EventStream` / `EventPublisher` | Kafka (consumir, commit, publicar) | `InMemoryBus` |
| `WarehouseWriter` / `KpiReadModel` | Snowflake | `InMemoryWarehouse` |

**Regla:** un puerto nace solo si hay I/O externo **y** hace falta un fake. Si no, es una función. Sin contenedor de DI, sin un caso de uso por clase, sin mappers entre capas salvo que haya un cambio real de forma.

dbt (silver/gold) **queda fuera del hexágono**: es SQL y se valida con tests de dbt. El front tampoco forma parte.

### 2.3 Cómo se valida la arquitectura

`import-linter`, configurado en `pyproject.toml`, ejecutado en `make test` y en el gate de cada merge:

1. **layers:** `entrypoints > application > ports > domain`.
2. **forbidden:** `domain`, `ports` y `application` no importan `adapters`.
3. **forbidden:** `adapters` no importan `application` ni `entrypoints`.
4. **independence:** `adapters.snowflake`, `adapters.kafka` y `adapters.source_http` no se importan entre sí.
5. **forbidden externos:** `domain`, `ports` y `application` no importan `snowflake`, `confluent_kafka`, `fastapi`, `httpx`, `uvicorn`.

Una violación rompe el build. Además, el revisor comprueba que `entrypoints/*` no contiene lógica de negocio.

### 2.4 Lógica duplicada: riesgo principal

El stream enriquece en Python y la vista `V_SALES_LINES` en SQL. Deben coincidir en todo.
- Un único documento de reglas (esta sección y §1) y un único conjunto de fixtures.
- **Test de paridad (Q1):** los mismos tickets pasan por el dominio Python y por dbt en un esquema temporal; se comparan fila a fila.
- **Reconciliación (Q3):** vista contra último mensaje por clave de `sales.enriched`.
- Redondeo único: `Decimal` a 2 decimales, `ROUND_HALF_UP`, por línea, en ambos lados.

## 3. Datos: medallón y estrella

Esquemas configurables con `SNOWFLAKE_SCHEMA_PREFIX` (vacío en evaluación → `BRONZE`, `SILVER`, `GOLD`; cada agente usa el suyo para no pisarse).

| Capa | Contenido |
|---|---|
| **BRONZE** | Crudo, append-only, con metadatos de carga (`_loaded_at`, `_source_file`, `_kafka_partition`, `_kafka_offset`). Una tabla por entrada: exports pos-b, tickets pos-a, catálogo, snapshots de tiendas, FX, control totals. Tabla `REJECTS` con motivo. Sin PII |
| **SILVER** | Limpio y tipado (`stg_*`): líneas unificadas pos-a + pos-b, deduplicadas y con última versión; catálogo ordenado; tiendas; FX |
| **GOLD** | Estrella: `dim_store` (SCD2), `dim_product` (SCD2 por SKU), `dim_date`, `fct_fx_rate` (rellenada as-of), `fct_sales_line` (grano ticket + línea). **`V_SALES_LINES`** sobre ellas. Agregados `agg_store_day` y `agg_model_country_day` para la API. `pipeline_runs` (auditoría y frescura) |

Decisiones:
- **Reconstrucción completa** de silver y gold en cada `run-day` (≈350k líneas en el dataset de desarrollo): idempotente y sin lógica de ventanas. Incremental queda como mejora si se mide que hace falta.
- La carga a bronze usa `PUT` a stage interno + `COPY INTO`. Idempotente por (`topic`, `partition`, `offset`) y por (`fichero`, `sha256`).
- `deploy` crea esquemas y tablas bronze, ejecuta `dbt run` y deja la vista creada aunque esté vacía. Sin `ACCOUNTADMIN`.
- `backfill FROM TO` integra todo lo publicado hasta `TO`; `run-day DATE` es el mismo caso de uso con un solo día. Ninguno toca el reloj.

## 4. Streaming (`sales.enriched`)

- Consumer group propio, `auto.offset.reset=earliest`, commit tras publicar (at-least-once). Reprocesar es seguro: la salida es idempotente por clave.
- Productor idempotente. Clave: `TICKET_ID-LINE_NO`. Valor: contrato `sales-enriched.schema.json`. Se republica cuando llega una versión superior.
- Estado en memoria: catálogo (reproduciendo `catalog.products` desde el principio y siguiéndolo), tiendas y FX (HTTP, refresco al avanzar el reloj). El catálogo se procesa **antes** que los tickets.
- Latencia objetivo: < 10 s. Presupuesto del enunciado: 60 s.
- Mensajes rechazados: log estructurado con motivo y contador. DLQ en topic, como mejora.

## 5. API y dashboard

**API** (FastAPI, contrato `contracts/serving-api.yaml`):
- **No consulta Snowflake por petición.** Carga los agregados en memoria y los recarga cuando cambia `loaded_at` en `pipeline_runs` (sondeo cada 15 s; límite del contrato: 5 min). Varios workers de uvicorn.
- Importes serializados como número JSON con 2 decimales (`Decimal`, no `float`).
- Errores 400 y 404 en `application/problem+json`. FastAPI devuelve 422 por defecto: hay que sustituirlo.
- Todos los días del rango, con `has_data: false` y ceros si no hay actividad.
- Presupuesto: p95 < 300 ms con `platform/k6` (150 VUs). Se mide en Q4; si hace falta, caché LRU para `products/top`.

**Dashboard** (`web/`, módulo independiente):
- Vite + TypeScript + React. Tipos generados con `openapi-typescript` desde `contracts/serving-api.yaml`. TanStack Query para datos. Gráficos con Recharts.
- Solo habla con `/v1/*`. nginx hace de proxy de `/api` hacia `api:5000` (mismo origen, sin CORS).
- Vistas: KPIs diarios por país, ficha de tienda (moneda local y EUR, tasa de devolución), top productos, frescura de datos. Estados de carga, error y vacío en todas.
- Tests con Vitest y Testing Library. API simulada con MSW.

## 6. Infra local

- `compose.app.yaml` propio (el `docker-compose.yaml` del kit solo levanta origen y Kafka y podrían sustituirlo).
- Servicios: `job` (perfil `jobs`), `stream`, `api`, `web`. Una imagen Python con varios comandos; `web` con build multi-stage Node → nginx.
- Nuestros servicios **no dependen** del `redpanda` ni del `source-system` del kit: usan `SOURCE_BASE_URL_DOCKER` y `KAFKA_BOOTSTRAP_SERVERS_DOCKER`.
- La clave privada se monta `./secrets:/run/secrets:ro`. Nunca va en la imagen.
- `api` y `web` con healthcheck; `make api` y `make web` usan `up -d --build --wait`. `stream` con `restart: unless-stopped`.
- `make stop` ejecuta solo `docker compose -f compose.app.yaml down`.
- `make test` corre en contenedor y no necesita Snowflake. Los tests de integración llevan `@pytest.mark.snowflake` y se saltan sin credenciales. `make dev-test` usa `uv` en el host.

## 7. TDD y calidad

Pirámide:

| Nivel | Qué | Dónde |
|---|---|---|
| Unitario | Dominio puro, casos reales del origen | `tests/unit/` |
| Casos de uso | Con fakes de los puertos | `tests/application/` |
| Contrato | Respuestas de la API contra OpenAPI; mensajes contra JSON Schema | `tests/contract/` |
| Arquitectura | `lint-imports` | `pyproject.toml` |
| dbt | `dbt test` y unit tests de dbt | `dbt/` |
| Paridad / reconciliación | Python ↔ SQL, vista ↔ topic, gold ↔ control totals | `tests/parity/` |
| Integración | Snowflake y Kafka reales | `tests/integration/` (marcados) |

**Integridad de los tests** (el riesgo de la IA es ajustar el test al código):
1. El agente escribe primero los tests (commit rojo, `test(...)`) y los envía al lead con `RED`.
2. El lead los revisa contra el contrato y responde `GO`. Sin `GO` no se implementa.
3. El commit verde (`feat`/`fix`) **no modifica** los tests del commit rojo. Si el test está mal, se avisa al lead y se corrige en un commit `test(...)` propio y explicado.
4. Los fixtures salen de casos reales y están en `tests/fixtures/` (pocos, pequeños y versionados). El código de producción nunca lee `source-system/data`.
5. `scripts/check_tdd.sh` (opcional): lista los commits `feat`/`fix` que tocan tests existentes.

## 8. Orquestación con herdr-core

### 8.1 Agente por módulo (no por tarea)

| | Por módulo (elegido) | Por tarea |
|---|---|---|
| Contexto | Persistente: conoce su dominio | Se pierde en cada tarea |
| Conflictos | Cada agente es dueño de sus directorios | Varios agentes tocan los mismos ficheros |
| Coste | Pocos agentes largos | Muchos arranques |
| Paralelismo | Entre módulos | Alto, pero con más merges |

Dentro de un módulo las tareas son **secuenciales**. Se añaden agentes efímeros por tarea solo para revisión (`reviewer`) o spikes de investigación.

### 8.2 Agentes y propiedad

| Agente | Es dueño de | Tareas |
|---|---|---|
| `lead` (esta sesión) | `pyproject.toml`, `Makefile`, `Dockerfile`, `compose.app.yaml`, `.githooks/`, `src/retail/config.py`, `src/retail/ports/`, `src/retail/domain/models.py`, `docs/`, `AGENTS.md` | X, Q |
| `domain` | `src/retail/domain/` (salvo `models.py`), `tests/unit/` | D |
| `dbt` | `dbt/`, `sql/`, `tests/parity/` (con `lead`) | W |
| `ingest` | `application/ingest/`, `infrastructure/source_http/`, `infrastructure/snowflake/warehouse_writer.py/`, `entrypoints/pipeline.py` | I |
| `stream` | `application/enrichment/`, `infrastructure/kafka/`, `entrypoints/stream.py` | S |
| `api` | `application/kpis/`, `infrastructure/snowflake/kpi_reader.py/`, `entrypoints/api.py` | A |
| `web` | `web/` | F |

Reglas:
- **Contratos primero:** el `lead` publica `ports/` y `domain/models.py` en la Fase 0. Cualquier cambio en ellos pasa por el `lead`; los demás lo proponen con `CONTRACT-CHANGE`.
- Los ficheros compartidos (`pyproject.toml`, `Makefile`, compose) los edita solo el `lead`; el resto pide el cambio.
- Cada agente trabaja en su **git worktree** y su rama (`feat/<módulo>`), fuera del repo:
  ```sh
  git worktree add ../data-engineer-challenge.wt/domain -b feat/domain main
  ```
- **Recursos compartidos:** el reloj del origen y el trial de Snowflake son globales. Hasta la Fase 3 los agentes usan fixtures y fakes; solo el `lead` mueve el reloj. En Snowflake cada agente usa su propio `SNOWFLAKE_SCHEMA_PREFIX` y su propio `KAFKA_GROUP_PREFIX`.

### 8.3 Lanzamiento y comunicación

```sh
hc run --bg --name domain --cwd ../data-engineer-challenge.wt/domain pi \
  "Role: domain agent. Read AGENTS.md and docs/referencia/plan.md §1,§2,§7. Tasks: D1..D3. Scope: src/retail/domain/ and tests/unit/ only. TDD gate: send RED before implementing. No subagents. Report with: hc send $HC_TERMINAL_ID '<msg>'"
hc wait --children any        # una espera por llamada
hc run --bg --rm --no-notify --name build docker compose -f compose.app.yaml build   # comandos lentos fuera del turno
```

Formato de mensaje (una línea; si hay detalle, a `/tmp/de-coord/<agente>.md` y se envía la ruta):

```
[<TASK-ID>] <RED|DONE|BLOCKED|QUESTION|CONTRACT-CHANGE>: <una línea>. Ref: <sha o ruta>
```

- Entre pares solo se pregunta por un puerto ya publicado (`hc send <agente> "..."`). Cualquier cambio de contrato va al `lead`.
- Los hijos no lanzan otros agentes.
- El `lead` lee el estado real (`git log`, `hc read`) antes de dar una tarea por cerrada; nunca infiere éxito de un mensaje.

### 8.4 Integración y commits

- **Un cambio, un commit**, Conventional Commits en inglés (ver `AGENTS.md`), con trailers `Task:` y `Agent:` para trazabilidad (`git log --grep`, `git log --format=%(trailers)`).
- Antes de avisar `DONE`: `git rebase main`, `make test` en verde, `lint-imports` en verde.
- El `lead` integra con `git merge --ff-only` (historial lineal) y es el único que hace `git push origin main` al repo privado `Villoh/data-engineer-challenge-ams`. Las ramas `feat/*` y los worktrees son solo locales.

## 9. Fases y tareas

```mermaid
flowchart LR
    P0[Fase 0<br/>lead] --> P1a[domain] & P1b[dbt] & P1c[api] & P1d[web]
    P0 --> P1e[stream: bus + estado]
    P1a --> P2a[stream: enrich]
    P1b --> P2b[ingest]
    P1a & P1b & P1c & P1d & P2a & P2b --> P3[Fase 3<br/>integración lead]
    P3 --> P4[Fase 4<br/>README y entrega]
```

### Fase 0: cimientos (lead, secuencial). **Completada**

Entregado: `pyproject.toml` + `uv.lock`, `config.py`, `python -m retail`, `domain/models.py`, `ports/`, fakes compartidos (`tests/fakes/`), fixtures (`tests/fixtures/`), contrato de bronze (`docs/referencia/bronze.md`), 6 contratos de import-linter, hook `commit-msg`, `Dockerfile`, `compose.app.yaml` y Makefile. `make test` y `make dev-test` en verde. Detalles aprendidos: el Makefile del kit fijaba `/bin/bash` (no existe en NixOS; se quitó), y Docker crea un directorio si se monta una clave inexistente (guardia `check-key`).

| ID | Tarea |
|---|---|
| X1 | Esqueleto: `pyproject.toml` (uv, ruff, pytest, import-linter), `src/retail/`, `config.py`, `python -m retail` |
| X2 | `ports/` y `domain/models.py` (dataclasses inmutables). **Publicar. Es el contrato de todos** |
| X3 | `tests/fixtures/` con los casos sucios de §1 |
| X4 | Contratos de import-linter (§2.3) y hook `commit-msg` en `.githooks/` |
| X5 | `Dockerfile`, `compose.app.yaml` y objetivos del `Makefile` delegando en `python -m retail` |

### Fase 1: en paralelo

| Módulo | Tareas (TDD, en orden) | Depende de |
|---|---|---|
| `domain` | D1 normalizar dinero/cantidad/formatos; D2 versionado y deduplicación; D3 día de negocio por zona horaria; D4 FX as-of; D5 SCD2 de tiendas; D6 SCD2 de productos (orden, `D`); D7 `enrich_line`; D8 motivos de rechazo | X2, X3 |
| `dbt` | W1 DDL bronze y macro de prefijo de esquema; W2 silver `stg_*`; W3 dimensiones SCD2; W4 FX; W5 `fct_sales_line` y `V_SALES_LINES`; W6 agregados y `pipeline_runs`; W7 tests de dbt; W8 reconciliación con control totals | X2, X3 |
| `api` | A1 `KpiReadModel` y fake; A2 caché y casos de uso; A3 endpoints, validación y Problem Details; A5 test de contrato OpenAPI | X2 |
| `web` | F1 scaffold y tipos desde OpenAPI; F2 cliente, hooks y MSW; F3 vistas; F4 estados vacío/error/carga; F5 imagen nginx; F6 tests | X1 |
| `stream` | S1 adaptador Kafka (consumir, commit, publicar) con `InMemoryBus` | X2 |
| `ingest` | I1 cliente HTTP del origen (reintentos, backoff, `Retry-After`, sha256) | X2 |

### Fase 2: dependen de la Fase 1

| Módulo | Tareas | Depende de |
|---|---|---|
| `stream` | S2 caso de uso de enriquecimiento; S3 estado (catálogo, tiendas, FX); S4 latencia, idempotencia y apagado limpio | D7, S1 |
| `ingest` | I2 cargadores bronze idempotentes (quitando PII); I3 lector Kafka por lotes hacia bronze con `REJECTS`; I4 `deploy`/`backfill`/`run-day`; I5 `pipeline_runs` | W1, S1, D2 |
| `api` | A4 adaptador Snowflake de lectura; A6 ajuste con k6 | W6 |

### Fase 3: integración (lead)

| ID | Tarea |
|---|---|
| Q1 | Test de paridad Python ↔ dbt |
| Q2 | E2E con el origen real: `backfill` + `run-day` día a día con `stream` activo |
| Q3 | Reconciliación: vista ↔ `sales.enriched`; gold ↔ control totals |
| Q4 | `make load-test` (p95 < 300 ms) |
| Q5 | `make selfcheck` y `make stop` limpio |
| Q6 | Mover el enunciado a `docs/enunciado/readme.md` y escribir el `README.md` propio |

## 10. Riesgos

| Riesgo | Mitigación |
|---|---|
| Lógica SQL y Python divergen | Paridad (Q1) y reconciliación (Q3); fixtures únicos |
| Reglas de negocio mal interpretadas (`discount`, `qty=0`, redondeo) | Validar con control totals en W8 antes de cerrar gold |
| p95 de la API | Agregados en memoria, varios workers, medir en Q4 |
| Orden catálogo/tickets en el stream | Procesar catálogo primero; test específico |
| Agentes pisándose (reloj, Snowflake, ficheros) | Worktrees, prefijos por agente, reloj solo del lead |
| El agente ajusta el test al código | Gate `RED`/`GO` y regla de no tocar tests en commits verdes |
| Coste en Snowflake | XS con auto-suspend; reconstrucción completa solo mientras sea barata |
| Cambio de formato pos-b no documentado (v4.2) | Spike en D1 con ficheros antes y después del 10-12 |

## 11. Fuera de alcance (a declarar en el README)

MCP, CI, dbt incremental, DLQ en topic, autenticación en la API, observabilidad más allá de logs estructurados, despliegue en la nube.

## 12. Checklist de entrega

- [ ] `make deploy`, `stream`, `backfill`, `run-day`, `test`, `api`, `web`, `stop` funcionan desde cero
- [ ] `make selfcheck` en verde
- [ ] `make load-test` con p95 < 300 ms
- [ ] `lint-imports` y `dbt test` en verde
- [ ] Reconciliación contra control totals sin diferencias
- [ ] `README.md` propio: cómo ejecutar, decisiones, qué falta y qué haría con más tiempo; uso de IA declarado
- [ ] Sin `.env`, claves ni secretos en el historial
- [ ] Historial git con Conventional Commits en inglés
