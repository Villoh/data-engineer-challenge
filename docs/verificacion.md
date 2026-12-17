# Verificación

Cómo se comprueba que el resultado es correcto, cómo reproducirlo y qué números se midieron. Al final, lo que no se ha verificado. Para ejecutar el sistema, [operacion.md](operacion.md); para las reglas que se comprueban, [modelo-de-datos.md](modelo-de-datos.md).

## Tests por nivel

Recuento con `uv run pytest --collect-only -q` en esta rama: **438 tests** se ejecutan por defecto y 18 se omiten (los marcados `snowflake`, `kafka` o `mcp_http`). Pasan en unos 22 s en el host.

La suite es corta a propósito: cada test fija una regla del dominio, un caso sucio del dato, un contrato o un fallo real que se encontró con datos reales. No se cuenta por cantidad: la cobertura de líneas y ramas de `src/retail` es del 96,6 %, y la prueba fuerte es `make reconcile`, que compara la vista, el topic y los totales de control.

| Nivel | Dónde | Tests | Qué fija | Necesita |
|---|---|---|---|---|
| Unitarios | `tests/unit/` | 111 | Reglas de dominio puras: tickets, versiones, calendario, FX, SCD2, enriquecimiento, PII, reconcile | Nada |
| Casos de uso | `tests/application/` | 111 | Ingesta, stream y reconcile con dobles en memoria | Nada |
| Infraestructura | `tests/infrastructure/` | 66 | Adaptadores de Snowflake, Kafka, HTTP y dbt contra clientes falsos | Nada |
| Contrato | `tests/contract/` | 65 | Cada respuesta de la API valida contra `contracts/serving-api.yaml`. El mensaje de `sales.enriched` valida contra su JSON Schema en `tests/application/enrichment/test_message.py` | Nada |
| Arquitectura y utilidades | `tests/test_*.py` | 47 | `lint-imports`, herencia de puertos, CLI, configuración, fixtures, hook de commits | Nada |
| Scripts | `tests/scripts/` | 23 | `scripts/e2e.sh` contra un origen falso y órdenes simuladas, y la prueba de equivalencia incremental | Nada |
| dbt sin conexión | `dbt/project_tests/` | 15 | DDL contra bronze.md, `dbt parse`, prefijo de esquema, columnas de serving | Nada |
| Integración Snowflake | `tests/integration/snowflake/` | 7 | Cargador, idempotencia, 50.000 filas, `dbt run` en un esquema propio con sufijo aleatorio | Credenciales `SNOWFLAKE_*` |
| Integración Kafka | `tests/integration/kafka/` | 9 | Publicar, consumir, confirmar y reanudar contra un Redpanda desechable | Docker |
| Integración MCP | `tests/integration/mcp/` | 2 | El servidor MCP en un puerto local, con un cliente real | — |
| dbt contra Snowflake | `dbt/` | 52 unitarios y 83 de datos | Reglas de silver y gold con entradas simuladas; claves, relaciones, contabilidad y conciliación | Credenciales y bronze cargado |
| Dashboard | `web/src/` | 117 | Cliente, hooks, estados, accesibilidad | Node (en la imagen) |

La suma de los niveles que se ejecutan por defecto es 438; con los 18 de integración, 456. Los 117 del dashboard (incluida la suite axe) se ejecutan con `npm test` en la imagen de Node, aparte.

```bash
make test                                   # en contenedor: pytest -q && lint-imports
make dev-test                               # en el host: pytest, lint-imports, ruff check, ruff format --check
uv run pytest tests/unit                    # un nivel
uv run pytest -m snowflake tests/integration/snowflake   # necesita SNOWFLAKE_* (usa su propio prefijo y lo borra)
uv run pytest -m kafka tests/integration/kafka           # levanta su propio Redpanda; nunca usa el del kit
uv run pytest dbt/project_tests             # dbt parse, sin conexión
```

Los fixtures (`tests/fixtures/`, generados por `scripts/make_fixtures.py`) cubren los casos sucios: latido, JSON truncado, versión 2, duplicado, coma decimal, `qty = 0`, devolución, cruce de medianoche, FX de fin de semana, cambio de precio, de familia y de región, y borrado de catálogo.

**TDD con puerta.** Cada tarea tuvo un commit rojo `test(...)`, una aprobación del lead y un commit verde que no edita los tests del rojo. Al escribir este documento hay 67 commits `test(` y 64 `feat(`/`fix(` en el historial: `git log --grep 'Task: D3'` o `git log --format='%h %s %(trailers:key=Agent,valueonly)'`.

## `make reconcile`

Solo lectura. Compara tres fuentes independientes entre sí y no escribe nada ni confirma offsets (usa un grupo `reconcile-<hex>` propio):

1. **Vista contra topic.** Lee toda `GOLD.V_SALES_LINES` y todo `sales.enriched` (el último mensaje de cada clave gana) y compara línea a línea, campo a campo, con importes redondeados a céntimos. Solo las tiendas de pos-a deben estar en el topic. `event_ts` no está en la vista y no se compara.
2. **Gold contra totales de control.** Reagrega la vista por tienda y día y la contrasta con `/v1/control-totals`, un sistema independiente de los TPV. Tolera hasta un céntimo en importes; las cuentas enteras deben coincidir.

Como ~2 % de las líneas llega con días de retraso, los días recientes no pueden coincidir todavía. Un día es **settled** si su fecha es `<= reloj - 6 días` (`--settle-days`, 6 por defecto) y **settling** si es posterior. Solo los settled deciden el resultado.

```text
view lines: N (pos-a: N)
topic lines: N (messages: N, unreadable: N)
control totals checked for N days

== settled days (up to YYYY-MM-DD)
lines, view against topic:
no differences between the view and the topic
control totals, gold against source:
no discrepancies between the totals

== settling days (after YYYY-MM-DD): late lines are expected, not a failure
...
RESULT: OK
```

Esto es la estructura de `format_report` (`src/retail/application/reconcile.py`) con valores sustituidos por `N`.

| Parte | Cómo leerla |
|---|---|
| `lines only in view` / `only in topic` / `field mismatches` | Claves que solo existen en un lado o campos distintos, con 5 ejemplos. Deben ser 0 en los días settled |
| `N discrepancies (campo: n, ...)` | Totales de gold distintos de los del origen por tienda y día, con 5 ejemplos |
| `missing_in_expected` / `missing_in_actual` | Una tienda y día listada solo en un lado y no vacía |
| Sección *settling* | Informativa: no cambia el código de salida |
| Código de salida | 0 = `OK`; 1 = `FAILED` o el origen no responde; 2 = falta configuración |

Para otra ventana, con `.env` cargado (`set -a; . ./.env; set +a`): `docker compose -f compose.app.yaml run --rm --build job reconcile --settle-days 3`.

## dbt

Detalle en [dbt.md](referencia/dbt.md). Con las variables `SNOWFLAKE_*` cargadas (`set -a; . ./.env; set +a`) y desde la raíz del repositorio:

```bash
uv run dbt test --project-dir dbt --profiles-dir dbt --select test_type:unit
uv run dbt test --project-dir dbt --profiles-dir dbt --select test_type:data
uv run dbt show --project-dir dbt --profiles-dir dbt --select control_totals_diff   # vacío = gold coincide con el origen
```

Los tests de datos incluyen `assert_pos_a_messages_accounted`, `assert_pos_b_rows_accounted` (nada desaparece en silver), `assert_no_line_lost_in_fct_sales_line` (solo se excluye lo que no tiene historia ni cotización), `assert_gold_serving_contract` (nombres, orden y tipos de los objetos de serving) y `assert_gold_matches_control_totals`. `dbt_utils` no se usa: `unique_combination` es un test genérico local.

## Selfcheck y prueba de carga

- `make selfcheck` (kit, no modificado): comprueba que se puede leer la vista, el topic y la API con la forma de los contratos. No comprueba que los datos sean correctos. Para incluir los tres destinos: `make selfcheck API=http://localhost:5000 KAFKA=localhost:19092`.
- `make load-test`: 150 usuarios virtuales con el perfil de `platform/k6/test.js`; umbrales `p95 < 300 ms` y menos de 1 % de errores en la fase de carga. Para medir sin Snowflake, `scripts/serve_synthetic.py` levanta la API real (mismo uvicorn y mismos workers) sobre un modelo sintético dimensionado con `platform/k6/params.json`: 5 países x 4.000 modelos x 42 días = 840.000 filas, el peor caso.

## Resultados medidos

Dataset de desarrollo (42 días, 164k tickets, 152k filas del TPV legacy), simulando al evaluador: `deploy`, `stream`, `backfill` 10-01..10-20 y `run-day` de cada día moviendo el reloj. Cifras del autor ([README](../README.md#verificación)):

| Comprobación | Resultado |
|---|---|
| `make reconcile` | **OK**: vista y topic idénticos (338.413 líneas del TPV nuevo, 0 diferencias de campo) y gold igual a los totales de control en los 42 días |
| API frente a totales de control | Devuelve exactamente los totales de una tienda y de un país; los errores son `application/problem+json` |
| `make selfcheck` | 14/14 |
| Tests de Python | 438 por defecto |
| Tests del dashboard | 117 |
| Tests de dbt contra Snowflake | 135 (52 unitarios y 83 de datos) |
| k6, 840.000 filas sintéticas, 4 workers | p95 79 ms, 0 % de errores |
| Conciliación de silver y `agg_store_day` en Python (dbt.md) | 1.608 tienda-día sin diferencias en unidades, neto local y devoluciones |

Ejecutar el SQL en Snowflake encontró un fallo que ninguna prueba sin conexión veía: `last_value ... ignore nulls` sin ventana explícita abarca toda la partición y daba a cada día la última cotización. Está corregido en `fct_fx_rate.sql` (`rows between unbounded preceding and current row`) y fijado por `fx_rate_fills_weekends_as_of_and_runs_to_the_last_business_date`.

## Lo que no se ha verificado

- **Otro dataset.** La evaluación usa fechas, tiendas y volúmenes distintos. `make e2e` levanta su propio origen, mueve el reloj y ejecuta `reconcile`, pero con el mismo dataset de desarrollo (un evaluador independiente probó además una ventana a mitad del rango, con las mismas líneas); la ausencia de fechas o tiendas fijas se apoya en revisión y en los fixtures. Tampoco se han probado datasets de órdenes de magnitud mayores.
- **Otra cuenta de Snowflake** distinta de la del autor, ni una clave privada con passphrase dentro del contenedor.
- **Importes en EUR:** los totales de control están en moneda local, así que no hay referencia independiente.
- **`make load-test`** desde el contenedor hacia `host.docker.internal:5000` agotó el tiempo en la máquina del autor; se midió con `--network host`. En otra máquina puede comportarse distinto.
- **Latencia de publicación de `sales.enriched`** (exigida: menos de un minuto): medida contra un kit real, con el stream recién arrancado, con un atraso de 20 días, tras más de 6 minutos de reloj parado y tras un reinicio. Un evaluador independiente encontró que el stream se caía por inactividad y republicaba el topic entero en cada reinicio; está corregido (ver [arquitectura.md](arquitectura.md)). Tras la corrección: atraso de 20 días con p95 de 19 s (antes 252 s), un día más tras la espera con p95 de 2,1 s y 0 líneas por encima de 60 s, reinicio con 17.338 líneas repetidas (antes 118.306). Quedan unas pocas líneas lentas por SKU que llegan tarde al catálogo, a propósito. No medida con volúmenes mucho mayores.
- **Formas reales de dato** listadas como abiertas en [dbt.md](referencia/dbt.md) (`try_to_number('1.0')` en cantidades, formatos de `exported_at`, fracciones en pos-b) y duplicados de pos-b con valores distintos: ese apartado se escribió con bronze vacío. El README informa de la ejecución completa, pero no he vuelto a comprobarlo.
- **Días recientes.** Los últimos ~6 días pueden cambiar con líneas tardías; `reconcile` los marca como *settling* y no los juzga.
- **Memoria del stream:** una entrada por línea vista y hasta 100.000 líneas pendientes; marcado con `# shortcut:` y no probado con meses de ejecución.
- **Lo que no he ejecutado al escribir estos documentos:** los tests de integración de Snowflake y Kafka, y cualquier comando contra el reloj del origen en esta rama. `make test` en contenedor, los 117 del dashboard, `make e2e` y `make selfcheck` sí se ejecutaron (ver el README).
