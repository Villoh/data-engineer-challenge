# CI y prueba de extremo a extremo

Qué comprueba cada job de GitHub Actions, qué secretos necesita, cómo lanzar el extremo a extremo a mano y qué **no** puede demostrar. Para el flujo de evaluación manual, [operacion.md](operacion.md); para qué significan los resultados de `make reconcile`, [verificacion.md](verificacion.md).

## Jobs de `.github/workflows/ci.yml`

Permisos mínimos (`contents: read`) y acciones fijadas por etiqueta completa. No hay ningún secreto en los jobs de `push` y `pull_request`.

| Job | Cuándo | Qué hace |
|---|---|---|
| `test` | push, PR, manual | `uv sync` con `uv.lock` congelado (`UV_FROZEN=1`: un lock desfasado falla) y `make dev-test`: pytest sin los marcadores `snowflake` y `kafka`, `lint-imports`, `ruff check` y `ruff format --check`. Python sale de `.python-version` |
| `dbt-offline` | push, PR, manual | `pytest dbt/project_tests` (DDL y contrato del gold) y `dbt parse`, que compila todos los modelos y macros sin conectar; el perfil solo necesita que las variables existan |
| `web` | push, PR, manual | En `node:22-alpine`, la misma imagen que `web/Dockerfile` (el repo no instala Node en el host): `npm ci`, `lint`, `typecheck`, `test` (vitest) y `build`; después construye la imagen de producción |
| `e2e` | **solo** manual y programado (lunes 03:17 UTC, rama por defecto) | Ver abajo. Se salta con un aviso si no hay secretos de Snowflake (forks) |

Los jobs que no son `e2e` no corren con el evento programado.

### Secretos del job `e2e`

Solo nombres; los valores van en *Settings → Secrets and variables → Actions*:

`SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE`, `SNOWFLAKE_PRIVATE_KEY` (el PEM completo) y, si la clave lo lleva, `SNOWFLAKE_PRIVATE_KEY_PASSPHRASE`.

La clave se escribe en `$RUNNER_TEMP/rsa_key.p8` con `umask 077` (modo 600), sin imprimirla, y se borra al final aunque el job falle. Los contenedores la reciben por el montaje de solo lectura de siempre.

**Coste:** cada ejecución carga días de verdad en Snowflake (un warehouse X-SMALL unos minutos). Con el programado semanal son créditos cada lunes; si la cuenta tiene un tope bajo, quita el `schedule` y deja solo `workflow_dispatch`.

## Qué hace `scripts/e2e.sh`

1. **Rechaza** si algo ya responde en el puerto del origen (`E2E_SOURCE_URL`, por defecto `localhost:3001`) o en el de Kafka (`E2E_KAFKA_ADDR`, `localhost:19092`), salvo `E2E_ALLOW_EXISTING=1`. Lo hace antes que nada: sin tocar el reloj, sin `make`, sin Docker. Código de salida 3.
2. Levanta su propio kit con `make source` y `SOURCE_CLOCK` en el primer día del dataset. El rango sale de `manifest.json` (el mismo que lee el origen) y se verifica con `GET /v1/clock`; ninguna fecha está escrita en el script.
3. `make deploy` y `make stream`.
4. Para cada uno de los `E2E_DAYS` días: mueve el reloj (`PUT /admin/clock`, cabecera `X-API-Key`) al día siguiente, que es cuando el origen publica ese día, y ejecuta `make run-day DATE=<día>`.
5. Espera a que el stream se ponga al día: lee su propio `/metrics` desde dentro del contenedor y exige `retail_stream_caught_up == 1` de un ciclo que terminó más de 7 s después del último movimiento del reloj (el gauge se muestrea cada 5 s).
6. `make reconcile`. Si sale distinto de 0, el script sale con ese código.
7. **Lee el informe.** Si reconcile salió con 0 pero no comparó ningún día asentado (*settled*), el script **falla con código 4** (`proved nothing`). Tampoco acepta un informe que no sabe leer.
8. Limpieza en cualquier salida (`trap`) y, en el workflow, otra vez en un paso `if: always()` con `--cleanup --with-kit` por si el job se cancela: `make stop`, el kit (solo si lo levantó él) y `DROP SCHEMA IF EXISTS` de los tres esquemas `CI<id>_BRONZE|SILVER|GOLD`.

### Aislamiento

- `SNOWFLAKE_SCHEMA_PREFIX` y `KAFKA_GROUP_PREFIX` valen `ci<id>_`, con `<id>` el `run_id` y el intento de GitHub (`E2E_RUN_ID`). `scripts/e2e_drop_schemas.py` solo acepta prefijos con esa forma (`ci` + minúsculas o dígitos + `_`): no puede borrar `BRONZE`, `SILVER`, `GOLD` ni el esquema de otra persona.
- Proyectos de compose propios (`de-e2e-<id>` para la app y `de-e2e-kit-<id>` para el kit): `make stop` del e2e nunca toca la API ni el dashboard del proyecto `de-app`. El `COMPOSE_PROJECT_NAME` del entorno gana al `name:` de `compose.app.yaml`.
- `MAKEFLAGS=e` para que un `.env` local no pise los prefijos.

### Límite local conocido

El `docker-compose.yaml` del kit fija `container_name: de-redpanda` y `de-source-system`. Si queda un kit **parado** de una ejecución anterior (`docker ps -a`), el e2e falla en `make source` con "container name already in use". Bórralos con `docker rm de-redpanda de-source-system` y repite. En un runner limpio de GitHub no ocurre.

### Cuántos días

El valor por defecto es `settle_days + 3` (9 hoy). `settle_days` se lee del valor por defecto de `make reconcile` en `retail.entrypoints.cli`, no se copia, así que si cambia allí cambia aquí. Con 9 días quedan 4 asentados al final. `reconcile` trata como *settling* los últimos `settle_days` días porque el origen entrega ~2 % de las líneas con 1-5 días de retraso; solo los días asentados cuentan como prueba.

`--days N` (o `E2E_DAYS`) permite otra duración. Si deja menos de 2 días asentados, el script lo avisa por `stderr` y **sale con 4** salvo que se pase `--smoke`, que está para comprobar el montaje (arranca, mueve el reloj, integra, limpia) y dice claramente que no demostró nada sobre los datos.

## Ejecutarlo a mano

```bash
make e2e ARGS="--dry-run"        # solo imprime lo que haría; no ejecuta ni consulta nada
make e2e                         # el real: 9 días, kit propio, esquemas ci<id>_
scripts/e2e.sh --days 3 --smoke  # prueba rápida del montaje
scripts/e2e.sh --cleanup --with-kit   # limpia una ejecución cancelada (mismo E2E_RUN_ID)
```

Necesita Docker, `uv`, `make`, Python 3 y las variables `SNOWFLAKE_*` (como `.env`) con la clave de verdad. `--dry-run` no necesita nada.

> **Junto a tu propio stack.** El kit del e2e usa los mismos nombres de contenedor y puertos que el kit de `make source` (`de-redpanda`, `:3001`, `:19092`), así que con tu stack en marcha el script se niega (código 3). Solo con `E2E_ALLOW_EXISTING=1` reutiliza el origen y el Kafka que ya corren: entonces **mueve el reloj real de ese origen**, que no se puede retroceder, ni se levanta ni se baja el kit. Hazlo solo si ese reloj no le importa a nadie (en este repo lo controla el lead). Los esquemas y los grupos de consumo siguen siendo `ci<id>_`, y la app sigue en su proyecto de compose, así que tus `BRONZE/SILVER/GOLD` y tus contenedores `de-app` no se tocan.

### Variables

| Variable | Por defecto | Para qué |
|---|---|---|
| `E2E_DAYS` | `settle_days + 3` | Días a integrar (`--days` gana) |
| `E2E_RUN_ID` | `GITHUB_RUN_ID` + `a` + intento, o la hora | Identificador de los prefijos y los proyectos |
| `E2E_ALLOW_EXISTING` | vacío | `1` permite usar un origen o Kafka que ya corren |
| `E2E_SOURCE_URL`, `E2E_KAFKA_ADDR` | `http://localhost:3001`, `localhost:19092` | Qué comprueba la guarda |
| `E2E_MANIFEST` | `source-system/data/manifest.json` | De dónde sale el primer día al levantar el kit |
| `E2E_TIMEOUT_S`, `E2E_POLL_S` | 600, 5 | Espera del origen y del stream |

Códigos de salida: 0 correcto, 2 uso o configuración, 3 rechazado por la guarda, 4 reconcile no demostró nada, otro: el paso que falló.

## Lo que no puede demostrar

- **Un origen distinto.** Usa el dataset del kit del repo y el reloj lo mueve el propio script; no prueba un evaluador con otro dataset, solo que nada está escrito a fuego.
- **Más de unos días.** Por defecto 9 de 42. Los cambios de dimensión o de tipo de cambio que llegan semanas después no se ejercitan.
- **Rendimiento ni latencia.** Espera a que el stream se ponga al día; no mide si publicó en menos de un minuto (eso lo da `retail_stream_publish_latency_seconds`).
- **Concurrencia real.** El evaluador mueve el reloj mientras el stream trabaja; aquí el script espera al stream entre día y día.
- **La API ni el dashboard.** `reconcile` compara vista, topic y control totales, no sirve ninguna petición. Tampoco los prueban `make selfcheck` ni la carga con k6, que siguen siendo manuales.
- **Una máquina limpia del evaluador.** Corre en un runner de GitHub con Docker, no en su entorno.
- **Nada si no hay secretos.** En un fork el job se salta y el verde de `ci.yml` no incluye el extremo a extremo.

La validación del propio script (sin Docker, sin Snowflake, sin origen real) está en `tests/scripts/`: ejecuta `e2e.sh` de verdad contra un origen simulado y un `make`, `docker` y `uv` de mentira que solo anotan sus llamadas.
