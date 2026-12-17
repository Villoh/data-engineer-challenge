# Retail Sales Lakehouse

Solución a la prueba de Data Engineer (enunciado original en [`docs/enunciado/readme.md`](docs/enunciado/readme.md)).

HTTP + Kafka → **Snowflake** (bronze / silver / gold en estrella) → **API** (`:5000`) → **dashboard** (`:8080`), más un job de streaming que publica cada línea enriquecida en `sales.enriched`.

```mermaid
flowchart LR
    H[API HTTP origen] --> ING[ingest<br/>deploy · backfill · run-day]
    K[[Kafka<br/>pos-a.tickets · catalog.products]] --> ING
    ING --> B[(BRONZE)] --> S[(SILVER)] --> G[(GOLD<br/>estrella)]
    S -.dbt.-> G
    K --> STR[stream] --> O[[sales.enriched]]
    H --> STR
    G --> API[API :5000] --> WEB[web :8080]
```

## Cómo se ejecuta

Requisitos: Docker, Python 3.12 y `make`. Todo corre en contenedores (Node solo existe dentro de la imagen del dashboard).

1. Crea tu cuenta Snowflake y ejecuta `setup/snowflake_setup.sql` (ver el propio script).
2. `cp .env.example .env`, rellena `SNOWFLAKE_ACCOUNT` y deja la clave privada en `secrets/rsa_key.p8`. El `.env` y `secrets/` no se versionan.
3. Origen y Kafka del kit: `make source`.

```bash
make deploy                       # crea/actualiza esquemas, tablas y modelos (idempotente, sin ACCOUNTADMIN)
make stream                       # enriquecimiento en segundo plano -> sales.enriched
make backfill FROM=2026-10-01 TO=2026-10-20
make run-day DATE=2026-10-21      # integra lo publicado hasta DATE
make api                          # :5000
make web                          # :8080
make reconcile                    # compara vista, topic y control totales (solo lectura)
make test                         # unitarios, casos de uso, contrato, arquitectura (en contenedor, sin Snowflake)
make stop
```

Otros: `make selfcheck`, `make load-test`, `make dev-test` (uv en el host, incluye ruff), `make hooks`.

## Decisiones

**Capas clásicas con interfaces explícitas, validadas por máquina.** `entrypoints` → `application` (casos de uso) → `ports` → `domain` (reglas puras); `infrastructure` (Snowflake, Kafka, HTTP, dbt) implementa los puertos. Los puertos son clases abstractas (`ABC`) y cada adaptador las hereda de forma explícita, como en Java: si falta un método, falla al construirse y no en la primera llamada. Hay puerto solo donde hay I/O externo cuya lógica necesito probar con un fake (el stream y el pipeline); en el resto es una función. `import-linter` lo exige en `make test` con 6 contratos. Probé que rompe con una violación deliberada. dbt y el front quedan fuera de las capas.

**Una regla, dos implementaciones, una conciliación.** El stream calcula `sales.enriched` en Python y la vista `V_SALES_LINES` lo calcula en SQL. En vez de confiar en que coincidan, `make reconcile` lee la vista y el topic completos y los compara línea a línea, y contrasta el gold con `/v1/control-totals` del origen (un sistema independiente de los TPV).

**Medallón.** Bronze es crudo y append-only (idempotente por offset de Kafka / fichero+fila), sin PII. Silver tipa, deduplica y normaliza. Gold: `dim_store` y `dim_product` SCD2, `fct_fx_rate` (cotización vigente a cada día), `fct_sales_line` y la vista, más agregados para la API. Cada `run-day` reconstruye silver y gold (~40 s con 490k líneas): es idempotente y absorbe sin lógica extra las líneas que llegan tarde.

**API sin consultas a Snowflake por petición.** Carga los agregados en memoria y los recarga cuando cambia `loaded_at` (sondeo cada 30 s, límite del contrato 5 min). Con k6 y una carga sintética de 840k filas: p95 79 ms con 4 workers, 0 % de errores.

**TDD con puerta.** Cada agente escribía primero los tests (commit rojo), el lead los revisaba contra el contrato y solo entonces se implementaba; un commit verde no toca los tests de su rojo. Está en el historial (`git log --grep 'test('`).

## Lo que los datos obligaron a decidir

Todo esto salió de analizar el origen, y cada punto tiene su test.

| Hallazgo | Tratamiento |
|---|---|
| **El TPV legacy v4.2 (desde 2026-10-12) intercambia `gross_amount` y `net_amount`** en el 100 % de las filas. Ignorarlo infla las ventas ~20 % | Se detecta **por fila** (`gross + tax = net`), nunca por fecha |
| Importes como número o como string en el mismo topic; decimales con coma o punto | Se parsean por valor a `Decimal`, redondeo único half-up por línea |
| JSON truncado, `HEARTBEAT`, reentregas, versión 2 que corrige precios | Se rechazan con motivo y se cuentan, o se deduplican (gana la mayor versión; la corrección se republica con la misma clave) |
| El 11 % de los mensajes cambia de día entre UTC y la tienda | Día de negocio en la zona de la tienda |
| FX solo en días laborables | Cotización vigente: la última publicada hasta ese día |
| Región, familia y precio **en el momento de la venta** | SCD2 de tiendas (por diferencias entre snapshots) y de productos (orden `changed_at`, `seq` no es monótono) |
| **263 ventas anteriores al alta de su SKU en el catálogo** | Nunca se descarta una venta por una dimensión tardía: antes del primer alta se usa la primera versión, tras un borrado la última. Solo se rechaza lo que no tiene historia |
| ~2 % de las líneas llegan 1–5 días tarde | Reconstrucción completa; el stream republica la línea con su clave cuando cambia lo que la determinaba |
| El alta de un SKU puede publicarse **días después** de sus ventas | El stream mantiene la línea pendiente y la publica cuando llega (lo destapó `make reconcile`: 41 líneas) |
| 30 % de los tickets llevan email | Nunca llega a Snowflake (ni en mensajes con JSON truncado) |
| El origen falla (5xx ~2 %), limita (429) y tiene latencia | Reintentos con backoff y `Retry-After`, límite propio de 15 req/s, sha256 de cada export |

## Verificación

Medido con el dataset de desarrollo (42 días, 164k tickets, 152k filas del TPV legacy), simulando al evaluador: `deploy` → `stream` → `backfill` 10-01..10-20 → `run-day` de cada día moviendo el reloj.

- `make reconcile`: **OK**. Vista y topic idénticos (338.413 líneas del TPV nuevo, 0 diferencias de campo) y gold = control totales del origen en los 42 días.
- La API devuelve exactamente los control totales de una tienda y de un país, y los errores son `application/problem+json`.
- `make selfcheck` 14/14 y `make test` en contenedor.
- Tests: 431 de Python (dominio, casos de uso, contrato OpenAPI y JSON Schema, arquitectura, fixtures), 117 del dashboard y 182 de dbt ejecutados contra Snowflake real (52 unitarios + 130 de datos).
- Ejecutar el SQL en Snowflake de verdad encontró un fallo que ninguna prueba offline veía: `last_value … ignore nulls` sin ventana explícita abarca toda la partición y daba a cada día la última cotización.

## Qué he dejado fuera

- **Autenticación** de la API y del MCP, y despliegue en la nube.
- **Un orquestador** (Airflow, Dagster): `run-day` lo lanza quien evalúa.
- **Observabilidad con un recolector**: las métricas se exponen en formato Prometheus (`/metrics`) y en una línea de log, pero no hay Prometheus ni alertas.
- **Incremental por defecto**: existe y está demostrado equivalente (ver abajo), pero con este volumen es más lento que reconstruir, así que es opcional.

## Límites conocidos

- El stream guarda en memoria una entrada por línea vista (`_versions`) y como máximo 100.000 líneas "no asentadas"; marcados con `# shortcut:` en el código. Un SKU que nunca llegue al catálogo mantiene su línea pendiente y retiene el commit de offsets (el replay tras reinicio es más largo, no incorrecto).
- Los últimos ~5 días de datos pueden cambiar cuando llegan líneas tardías; `make reconcile` los marca como *settling* y no como fallo.
- `make load-test` desde el contenedor k6 hacia `host.docker.internal:5000` agotó el tiempo en mi máquina (cortafuegos del host); lo medí con `--network host`.
- No probado: una clave privada con passphrase en el contenedor, un evaluador con otra cuenta de Snowflake distinta de la mía, datasets de órdenes de magnitud mayores.
- El conector de Snowflake imprime un `FutureWarning` y un aviso de proxy en cada comando.
- La tienda `XX-TST-999` aparece en pos-a pero en ningún snapshot ni control total: se rechaza como `UNKNOWN_STORE` (1.360 mensajes).

## Qué más he hecho

Lo que figuraba como "con más tiempo" está hecho:

- **Topic de rechazos** `sales.rejected`: los rechazos definitivos del stream, sin datos personales, con clave idempotente. Lo pendiente por una dimensión tardía no se publica. [Detalle](docs/arquitectura.md).
- **Métricas**: latencia de publicación (y líneas por encima de 60 s), cola pendiente y su edad, frescura del stream y de la API. `/metrics` en la API y, solo dentro del contenedor, en el stream.
- **CI y extremo a extremo**: `.github/workflows/ci.yml` y `scripts/e2e.sh`, que levanta su propio origen, mueve el reloj, ejecuta `run-day` y `make reconcile`, y falla si no comparó ningún día asentado. Lo ejecuté de verdad: 9 días, `RESULT: OK`, 4 días asentados comparados. No lo he ejecutado en GitHub. [Guía](docs/ci-e2e.md).
- **dbt incremental** (opt-in con `DBT_INCREMENTAL=1`): equivalencia demostrada contra Snowflake real, 96 comparaciones sin diferencias y 5 escenarios. Con 338.000 líneas es un 29 % **más lento** que la reconstrucción completa (21,3 s frente a 16,4 s, mediana de 3), así que no es el valor por defecto: sirve para escalar. [Diseño y prueba](docs/incrementalidad.md).
- **Servidor MCP** en `:7000/mcp` (`make mcp`): las cuatro herramientas del enunciado más `list_stores`, con el mismo JSON que la API. [Guía](docs/mcp.md).
- **Dashboard rediseñado**: tema claro y oscuro, accesibilidad verificada (axe sin violaciones en navegador real, contraste medido), movimiento que respeta `prefers-reduced-motion`. [Diseño](docs/dashboard-diseno.md).

## Qué haría con más tiempo

- Un recolector de métricas con alertas (latencia de publicación, cola pendiente).
- Ejecutar el e2e nocturno en GitHub y que publique su informe.
- Incremental con ventana en un volumen donde compense, y modo multiproceso de las métricas de la API.
- Probar el dashboard con un lector de pantalla real, y en Firefox y Safari.

## Uso de IA

He trabajado con asistentes de IA a lo largo de todo el proyecto, con un reparto de papeles claro:

- **Yo decidí** el diseño, la arquitectura (capas con interfaces explícitas), las convenciones y qué se hacía y qué no, y revisé y validé el resultado.
- **Un agente "lead"** se encargó de los contratos, la revisión, la integración y las pruebas contra Snowflake.
- **Agentes por módulo** (`domain`, `dbt`, `ingest`, `stream`, `api`, `web`, y después `mcp`, `ops` y `web-ui`) trabajaron en paralelo, cada uno en su `git worktree`, coordinados con herdr-core.

Las reglas del trabajo están escritas en [`AGENTS.md`](AGENTS.md): TDD con revisión previa (en la web, solo para el comportamiento), commits convencionales y propiedad de cada carpeta. Cada commit lleva los trailers `Task:` y `Agent:`, así que se puede ver quién hizo qué (`git log --format='%h %s %(trailers:key=Agent,valueonly)'`). El plan y sus decisiones están en [`docs/referencia/plan.md`](docs/referencia/plan.md).

## Documentación

Índice completo en [`docs/README.md`](docs/README.md).

| Documento | Contenido |
|---|---|
| [operacion.md](docs/operacion.md) | Requisitos, variables de entorno, cada objetivo de `make` y fallos frecuentes |
| [arquitectura.md](docs/arquitectura.md) | Capas, regla de dependencias, puertos y contenedores |
| [modelo-de-datos.md](docs/modelo-de-datos.md) | Bronze, silver, gold y `V_SALES_LINES` columna a columna |
| [verificacion.md](docs/verificacion.md) | Tests por nivel, `make reconcile` y resultados medidos |
| [api-y-dashboard.md](docs/api-y-dashboard.md) | Endpoints, errores, recarga y vistas del dashboard |
| [mcp.md](docs/mcp.md) | Servidor MCP: herramientas, paridad con la API y seguridad |
| [ci-e2e.md](docs/ci-e2e.md) | Jobs de CI y prueba de extremo a extremo |
| [incrementalidad.md](docs/incrementalidad.md) | dbt incremental: diseño, prueba de equivalencia y medidas |
| [dashboard-diseno.md](docs/dashboard-diseno.md) | Sistema de diseño, accesibilidad y movimiento del dashboard |
| [referencia/](docs/referencia/) | Contratos internos (`bronze.md`, `gold.md`, `dbt.md`) y el plan histórico (`plan.md`) |
