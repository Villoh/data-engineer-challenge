# Operación

Requisitos, configuración, cada objetivo de `make` con su comportamiento exacto, el flujo de evaluación paso a paso y los fallos que de verdad ocurren. Para entender qué hace cada pieza, [arquitectura.md](arquitectura.md); para comprobar que los datos son correctos, [verificacion.md](verificacion.md).

## Requisitos

- Docker con Compose v2, Python 3.12 y `make`. Node solo existe dentro de la imagen del dashboard.
- Una cuenta Snowflake preparada con `setup/snowflake_setup.sql`: rol propietario de la base, warehouse y usuario con autenticación por par de claves. `make deploy` no necesita `ACCOUNTADMIN`.
- El origen y Kafka del kit (`make source`) o los que dé el evaluador.

```bash
cp .env.example .env              # rellena SNOWFLAKE_ACCOUNT y el resto
mkdir -p secrets                  # la clave privada va en secrets/rsa_key.p8
make source                       # origen en :3001 y Kafka en :19092
```

`.env` y `secrets/` no se versionan. El `Makefile` hace `-include .env` y `export`, y `compose.app.yaml` pasa esas variables a los contenedores.

## Configuración

Todas son variables de entorno y solo `src/retail/config.py` las lee (dbt lee las `SNOWFLAKE_*` desde su perfil, ver [arquitectura.md](arquitectura.md#cómo-se-hace-cumplir)). Cada comando construye solo los ajustes que usa.

| Variable | Obligatoria | Por defecto | La usan |
|---|---|---|---|
| `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE` | Sí | | deploy, backfill, run-day, reconcile, api |
| `SNOWFLAKE_PRIVATE_KEY_PATH` | Sí | `./secrets/rsa_key.p8` solo para el montaje del `Makefile` | Igual. En contenedor siempre es `/run/secrets/rsa_key.p8` (montaje de solo lectura) |
| `SNOWFLAKE_PRIVATE_KEY_PASSPHRASE` | No | vacío | Igual |
| `SNOWFLAKE_SCHEMA_PREFIX` | No | vacío | Prefija `BRONZE`, `SILVER` y `GOLD` |
| `SOURCE_BASE_URL` | Sí | | backfill, run-day, stream, reconcile |
| `SOURCE_BASE_URL_DOCKER` | No | | Dentro de un contenedor gana a la anterior si está definida |
| `SOURCE_API_KEY` | No | `de-test-2026` | Igual que `SOURCE_BASE_URL` |
| `KAFKA_BOOTSTRAP_SERVERS` | Sí | | backfill, run-day, stream, reconcile |
| `KAFKA_BOOTSTRAP_SERVERS_DOCKER` | No | | Igual que `SOURCE_BASE_URL_DOCKER` |
| `KAFKA_GROUP_PREFIX` | No | vacío | Prefijo de los grupos de consumo |
| `REJECTED_TOPIC` | No | `sales.rejected` | stream: topic de rechazos definitivos |
| `METRICS_PORT`, `METRICS_SUMMARY_INTERVAL_S` | No | `9100`, `30` | stream: `/metrics` (solo dentro del contenedor) y resumen en log; 0 los desactiva |
| `MCP_ALLOWED_HOSTS` | No | vacío | mcp: nombres de host extra aceptados (localhost, `host.docker.internal` e IPs ya lo están) |
| `DBT_INCREMENTAL`, `DBT_FULL_REFRESH`, `DBT_LOOKBACK_HOURS` | No | desactivado, desactivado, `6` | `run-day` y `backfill`: dbt incremental opcional ([incrementalidad.md](incrementalidad.md)). `deploy` siempre reconstruye |
| `RETAIL_IN_DOCKER` | No | `1` en la imagen y en compose | Activa las variables `*_DOCKER` |

Valores de ejemplo para el kit en la propia máquina (`.env.example`): `SOURCE_BASE_URL=http://localhost:3001`, `SOURCE_BASE_URL_DOCKER=http://host.docker.internal:3001`, `KAFKA_BOOTSTRAP_SERVERS=localhost:19092`, `KAFKA_BOOTSTRAP_SERVERS_DOCKER=host.docker.internal:29092`.

## Objetivos de `make`

| Objetivo | Qué ejecuta | Comportamiento |
|---|---|---|
| `make help` | `grep` de los `##` del Makefile | Lista los objetivos |
| `make source` | `docker compose up -d --build redpanda source-system` | Compose del kit, no el nuestro. Con `SOURCE_CLOCK=YYYY-MM-DD` arranca con el reloj en esa fecha |
| `make deploy` | `job deploy` | Idempotente. Crea los tres esquemas (`CREATE SCHEMA IF NOT EXISTS`), ejecuta `sql/bronze/*.sql` y `sql/gold/*.sql` (`CREATE TABLE IF NOT EXISTS`) y lanza `dbt run`, que construye todos los modelos aunque bronze esté vacío. No toca el origen ni Kafka |
| `make backfill FROM= TO=` | `job backfill --from --to` | Integra los días de `FROM` a `TO` (`TO` se recorta a lo publicado) y todo lo que Kafka tenga. `FROM` posterior a `TO` termina con código 2 |
| `make run-day DATE=` | `job run-day --date` | Ver abajo |
| `make stream` | `up -d --build stream` | Arranca el enriquecimiento y devuelve el control. `restart: unless-stopped`. No necesita clave de Snowflake |
| `make test` | `run --rm --build test` | `pytest -q && lint-imports` en contenedor, sin Snowflake ni Kafka |
| `make api` | `up -d --build --wait api` | Devuelve el control cuando `/health` responde (comprueba cada 5 s, hasta 20 intentos) |
| `make web` | `up -d --build --wait web` | Arranca también la API, de la que depende. No comprueba la clave |
| `make reconcile` | `job reconcile` | Solo lectura. Código 0 si solo difieren días *settling*, 1 si hay otra diferencia o el origen falla, 2 si falta configuración |
| `make stop` | `down --profile jobs --remove-orphans` | Elimina `stream`, `api`, `web` y contenedores `job` o `test` sueltos del proyecto `de-app` |
| `make selfcheck` | `pip install` + `selfcheck/selfcheck.py` | Instala `selfcheck/requirements.txt` en el Python del host. `API=` y `KAFKA=` ajustan los destinos |
| `make load-test` | `docker compose --profile test run --rm load-test` | k6 del kit contra `TARGET_URL` (por defecto `http://host.docker.internal:5000`) |
| `make dev-test` | `uv run pytest`, `lint-imports`, `ruff check`, `ruff format --check` | En el host con uv |
| `make hooks` | `git config core.hooksPath .githooks` | Activa el hook de commits convencionales |
| `make mcp` | `up -d --build --wait mcp` | (Opcional) Servidor MCP en `:7000/mcp`. Comprueba la clave como `api`. Ver [mcp.md](mcp.md) |
| `make e2e` | `scripts/e2e.sh` | Extremo a extremo con su propio origen. **Mueve el reloj del origen**: se niega si ya hay uno en `:3001`. Ver [ci-e2e.md](ci-e2e.md) |

`deploy`, `backfill`, `run-day`, `api` y `reconcile` comprueban antes que exista la clave y, si no, salen con código 2 (ver [Fallos frecuentes](#fallos-frecuentes)).

**`make stop` no toca** el origen ni Kafka del kit, los datos de Snowflake, los topics (incluido `sales.enriched`) ni los offsets de los grupos de consumo: no hay volúmenes ni `-v`.

### Qué hace `run-day` y desde dónde reanuda

El origen publica el día D cuando su reloj llega a D+1. `run-day --date D` integra hasta `min(D, reloj - 1 día)`.

1. Lee el último `PIPELINE_RUNS` con `STATUS = 'SUCCESS'`. Empieza el día siguiente a su `LAST_BUSINESS_DATE`; si no hay ninguno, en el `period_start` del origen. Un día saltado se recupera y repetir la orden no carga nada nuevo.
2. Carga en bronze snapshots de tiendas, FX (con 10 días de margen hacia atrás), totales de control y exports de pos-b. Un día que el origen aún no publica (404 "aún no está publicado") se salta y lo recoge la siguiente ejecución.
3. Lee Kafka hasta alcanzar el final, inserta cada lote y solo entonces confirma los offsets (grupo `ingest`).
4. Ejecuta `dbt run` completo (silver y gold se reconstruyen).
5. Anota una fila en `GOLD.PIPELINE_RUNS`. La marca `LAST_BUSINESS_DATE` nunca retrocede. Si algo falla, anota `FAILED` y relanza el error.

`backfill` es la misma integración con un `FROM` explícito. Ambos son idempotentes: bronze ignora claves ya cargadas y gold se reconstruye entero.

## Flujo de evaluación

El origen solo publica lo anterior a su reloj. Para simularlo en local:

```bash
SOURCE_CLOCK=2026-10-21 make source        # primeros 20 días publicados
make deploy
make stream
make backfill FROM=2026-10-01 TO=2026-10-20
make api && make web
```

Después, día a día (el evaluador mueve el reloj; este bucle lo imita):

```bash
for d in 2026-10-21 2026-10-22; do
  next=$(date -d "$d +1 day" +%F)
  curl -s -X PUT -H 'X-API-Key: de-test-2026' -H 'Content-Type: application/json' \
       -d "{\"as_of\":\"$next\"}" http://localhost:3001/admin/clock
  make run-day DATE=$d
done
make reconcile
```

Mover el reloj publica en Kafka lo que pasa a estar ocurrido; el `stream` lo enriquece en segundos y `run-day` lo integra en bronze. La API sirve los datos nuevos como mucho unos 2 minutos después de que termine `run-day` ([api-y-dashboard.md](api-y-dashboard.md#frescura)); el dashboard consulta la frescura cada 30 s con la pestaña visible y recarga los datos solo cuando cambia.

## Duraciones

| Operación | Duración | Fuente |
|---|---|---|
| Reconstrucción de silver y gold en cada `run-day`, con 490k líneas | ~40 s | README |
| Carga de 50.000 filas a bronze con *array binding* | 5 s (40 s con valores en línea) | commit `3a3ef20` |
| `uv run pytest` (443 tests) | ~22 s | medido en esta rama |
| `make dev-test` (pytest, import-linter, ruff) | 12,5 s | medido en esta rama |
| `make load-test` | 85 s: 15 s de calentamiento y 70 s de carga | `platform/k6/test.js` |
| Ciclo del stream en reposo | hasta ~1 s (`poll` de 1 s); consulta el reloj del origen cada 5 s | `service.py`, `reference.py` |

No hay medidas registradas de `deploy`, de `backfill` ni de la construcción de imágenes: dependen de la máquina y de la caché de Docker.

## Líneas de log esperadas

Formato `%(asctime)s %(levelname)s %(name)s %(message)s`. Los comandos de ingesta muestran nivel INFO solo para `retail` (el conector de Snowflake registra cada consulta en INFO y se silencia).

`run-day` y `backfill` (salen por la terminal del `make`):

```text
INFO retail.application.ingest.source_loaders bronze load table=STORE_SNAPSHOTS inserted=N
INFO retail.application.ingest.source_loaders bronze load table=FX_RATES inserted=N
INFO retail.application.ingest.source_loaders bronze load table=CONTROL_TOTALS inserted=N
INFO retail.application.ingest.source_loaders bronze load table=POS_B_LINES inserted=N
INFO retail.application.ingest.kafka_loader kafka batch messages=N inserted=N rejected=N
INFO retail.infrastructure.dbt dbt run finished project=/app/dbt
INFO retail.application.ingest.pipeline run finished run_id=... kind=run-day from=... to=... last_business_date=...
```

`stream` (`docker compose -f compose.app.yaml logs -f stream`):

| Línea | Significado |
|---|---|
| `restored published lines=N messages=N seconds=S` | Al arrancar: versión y valor de cada línea leídos de `sales.enriched` (ver [arquitectura.md](arquitectura.md)). Unos 2,5 s con el dataset de desarrollo |
| `reference loaded as_of=D snapshots=N rates=N` | Tiendas y FX cargados; se repite al mover el reloj |
| `summary enriched=... pending=... unsettled=... latency_max_s=... over_limit=... caught_up=...` | Resumen cada `METRICS_SUMMARY_INTERVAL_S` (30 s): totales, líneas que aún pueden cambiar y latencia |
| `awaiting product in the catalog lines=N` (WARNING) | Ventas de un SKU cuyo alta de catálogo aún no ha llegado. Solo cuando N cambia; `lines=0` indica que se resolvieron |
| `rejected reason=... ref=topic:partition:offset detail=...` (WARNING) | Mensaje rechazado: latidos y JSON truncado son esperables |
| `stream failed: ...` | Salida con código 1: configuración, Kafka o origen no disponibles al arrancar |

Con el dataset de desarrollo, al publicarse todo el periodo se esperan 3 `NOT_A_TICKET` y 11 `MALFORMED_JSON`. Los últimos días permanecen *unsettled* tras el último movimiento del reloj; no es un bloqueo: los offsets avanzan hasta ellos y un reinicio solo relee desde ahí (ver [arquitectura.md](arquitectura.md)).

Rendimiento medido sobre el kit con el stream en contenedor (reloj movido 20 días de golpe, 156.336 líneas): p50 12 s y p95 19 s desde el mensaje de entrada, frente a p50 132 s y p95 252 s antes de acortar la espera de `fetch` (`fetch.wait.max.ms` 100 ms, en `infrastructure/kafka/consumer.py`) y leer hasta 2.000 tickets por ciclo (`_BATCH` en `application/enrichment/service.py`); en el host, unas 7.500 líneas/s frente a ~650. Un día tras 6 min sin mover el reloj: p95 2 s. No son variables de entorno: son constantes con su porqué en el código.

Tras un reinicio, las líneas que se releen (la cola no asentada) solo se vuelven a publicar si su valor cambió; las que sí cambian cuentan en `latency_max_s` y `over_limit` con su hora de entrada original. Tras un `kill -9`, la primera publicación llega a los ~12 s: lectura de `sales.enriched`, carga de tiendas y FX, catálogo, y el vencimiento de la sesión del consumidor muerto (`session.timeout.ms` 10 s, `heartbeat.interval.ms` 3 s, en `infrastructure/kafka/consumer.py`; el mínimo por defecto de Kafka y Redpanda es 6 s). Medido con tres `kill -9` (uno a mitad de ráfaga): el día siguiente sale con p95 13–18 s, el último mensaje de las 213.024 claves coincide con la versión más alta de `pos-a` y no hay ninguna republicación idéntica.

## Fallos frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| `Falta la clave privada de Snowflake: ./secrets/rsa_key.p8 ...` (código 2) | No existe el fichero. Sin la guardia, Docker crearía un directorio al montarlo | Dejar la clave en `secrets/rsa_key.p8` o apuntar `SNOWFLAKE_PRIVATE_KEY_PATH` a ella |
| `configuration error: Missing required environment variable X` (código 2) | `.env` incompleto o no exportado | Completar `.env`; el nombre de la variable está en el mensaje |
| `run-day` termina bien pero `last_business_date` no avanza | El reloj del origen no ha llegado a D+1; los días no publicados se saltan | Mover el reloj (`PUT /admin/clock`) y repetir `run-day` |
| `stream failed: Kafka at localhost:19092 did not answer within 10s` | Desde un contenedor `localhost` es el propio contenedor | Definir `KAFKA_BOOTSTRAP_SERVERS_DOCKER=host.docker.internal:29092` (y `SOURCE_BASE_URL_DOCKER`) |
| `backfill` o `run-day` se quedan sin mensajes y sin salir con Kafka inalcanzable | El consumidor reintenta en silencio y `caught_up()` nunca es verdadero (deducido del código, no reproducido) | Mismo arreglo; comprobar antes con `docker exec de-redpanda rpk cluster health` |
| `run failed: /v1/...: HTTP 503 after 5 attempts` (código 1) | El origen falla ~2 % de las llamadas y limita a 20 req/s; se agotaron los reintentos | Repetir: la ejecución queda anotada como `FAILED` y la carga es idempotente |
| `dbt run failed with exit code N:` seguido de las últimas 40 líneas | Error de SQL en un modelo o de conexión | Leer la cola; ejecutar `dbt` a mano según [dbt.md](referencia/dbt.md) |
| La API contesta 503 `Read model unavailable` y `/health` va bien | Aún no hay una ejecución correcta, o `deploy` y la API usan prefijos distintos | Ejecutar `run-day`; usar el mismo `SNOWFLAKE_SCHEMA_PREFIX` en todos los comandos |
| La API sirve datos viejos tras `run-day` | Sondeo cada 120 s por proceso | Esperar hasta 2 minutos |
| `PIPELINE_RUNS` creada antes con `TIMESTAMP_TZ` | `CREATE TABLE IF NOT EXISTS` no la altera ([dbt.md](referencia/dbt.md)) | `DROP TABLE` una vez y volver a ejecutar `deploy` |
| `make load-test` agota el tiempo contra `host.docker.internal:5000` | Cortafuegos del host del autor | Lanzar la misma imagen con `--network host` y `TARGET_URL=http://localhost:5000` |
| `FutureWarning` y aviso de proxy en cada comando | El conector de Snowflake | Inocuo |

Equivalente de `make load-test` con red del host:

```bash
docker run --rm --network host -v "$PWD/platform/k6:/scripts:ro" \
  -e TARGET_URL=http://localhost:5000 grafana/k6:0.54.0 run /scripts/test.js
```
