# API y dashboard

La API sirve los KPIs desde memoria y el dashboard los muestra. Este documento describe los endpoints, el formato de error, cómo se recarga el dato y qué estados tiene cada vista. Los ejemplos son del conjunto de datos de ejemplo de los tests (`tests/application/kpis/fake_read_model.py`, fechas 2026-10-01 a 2026-10-04): no son datos de Snowflake. Contrato: [`contracts/serving-api.yaml`](../contracts/serving-api.yaml). Objetos que lee: [gold.md](referencia/gold.md). Cómo se mide el rendimiento: [verificacion.md](verificacion.md).

## Endpoints

Fechas `from` y `to` inclusivas en `YYYY-MM-DD`, máximo 92 días. `country` es uno de `ES`, `FR`, `MX`, `PT`, `GB` (distingue mayúsculas).

| Endpoint | En el contrato | Parámetros | Devuelve |
|---|---|---|---|
| `GET /v1/kpis/daily` | Sí | `country`, `from`, `to` | Un objeto por día del rango y totales, en EUR |
| `GET /v1/stores/{store_code}/kpis` | Sí | `from`, `to` | Días y totales en moneda local y EUR, región y moneda actuales, `returns_rate` |
| `GET /v1/products/top` | Sí | `country`, `from`, `to`, `limit` (1 a 50, 10 por defecto) | Modelos por ventas netas en EUR, desempate por `model_code` ascendente |
| `GET /v1/meta/freshness` | Sí | | `last_business_date` y `loaded_at` |
| `GET /v1/stores` | No | `country` opcional | Tiendas para el selector del dashboard, ordenadas por código |
| `GET /health` | No (no está en el OpenAPI) | | `{"status":"ok"}`: solo vivo. Lo usa el healthcheck de compose |

Reglas comunes: `days` incluye todas las fechas del rango en orden; un día sin actividad lleva `has_data: false` y métricas a 0. `tickets` cuenta tickets con al menos una línea de venta; las ventas excluyen devoluciones, que van aparte y en positivo. `returns_rate` es `returns_units / sales_units` con 4 decimales y `null` sin ventas. Los importes son números JSON con como máximo 2 decimales (redondeo half-up; JSON no conserva el cero final, de ahí `130.0` y `50.5`). `family` y `model_name` de `/v1/products/top` son los actuales.

### Ejemplos

`GET /v1/kpis/daily?country=ES&from=2026-10-01&to=2026-10-03`

```json
{"country":"ES","currency":"EUR","from":"2026-10-01","to":"2026-10-03","days":[{"tickets":4,"sales_units":7,"sales_net_eur":130.0,"returns_net_eur":10.0,"date":"2026-10-01","has_data":true},{"tickets":2,"sales_units":4,"sales_net_eur":50.5,"returns_net_eur":0.0,"date":"2026-10-02","has_data":true},{"tickets":0,"sales_units":0,"sales_net_eur":0,"returns_net_eur":0,"date":"2026-10-03","has_data":false}],"totals":{"tickets":6,"sales_units":11,"sales_net_eur":180.5,"returns_net_eur":10.0}}
```

`GET /v1/stores/GB-LON-001/kpis?from=2026-10-01&to=2026-10-02`

```json
{"store_code":"GB-LON-001","country_code":"GB","currency":"GBP","region":"UK","from":"2026-10-01","to":"2026-10-02","days":[{"date":"2026-10-01","has_data":true,"tickets":4,"sales_units":6,"sales_net_local":200.0,"sales_net_eur":230.0,"returns_units":2,"returns_net_local":20.0},{"date":"2026-10-02","has_data":false,"tickets":0,"sales_units":0,"sales_net_local":0,"sales_net_eur":0,"returns_units":0,"returns_net_local":0}],"totals":{"tickets":4,"sales_units":6,"sales_net_local":200.0,"sales_net_eur":230.0,"returns_units":2,"returns_net_local":20.0,"returns_rate":0.3333}}
```

`GET /v1/products/top?country=ES&from=2026-10-01&to=2026-10-04&limit=2` (empate a 160,00 EUR resuelto por `model_code`; `family` es la actual, `CAMISAS`, aunque el primer día era `BASICOS`)

```json
{"country":"ES","from":"2026-10-01","to":"2026-10-04","items":[{"rank":1,"model_code":"M1","model_name":"Camisa","family":"CAMISAS","units":8,"sales_net_eur":160.0},{"rank":2,"model_code":"M2","model_name":"Abrigo","family":"ABRIGOS","units":2,"sales_net_eur":160.0}]}
```

`GET /v1/meta/freshness`

```json
{"last_business_date":"2026-10-02","loaded_at":"2026-10-05T06:00:00+00:00"}
```

`GET /v1/stores?country=GB`

```json
{"stores":[{"store_code":"GB-LON-001","country_code":"GB","currency":"GBP","region":"UK"}]}
```

## Errores

Todos los errores son `application/problem+json` con `type`, `title`, `status` y `detail`, incluidas las rutas desconocidas.

| Caso | Estado | Ejemplo de respuesta |
|---|---|---|
| Parámetro ausente, mal formado o fuera de rango (país, fecha, `limit` fuera de 1 a 50) | 400, no el 422 de FastAPI | `{"type":"about:blank","title":"Bad Request","status":400,"detail":"query.country: Input should be 'ES', 'FR', 'MX', 'PT' or 'GB'"}` |
| `from` posterior a `to`, o más de 92 días | 400 | `{"type":"about:blank","title":"Bad Request","status":400,"detail":"from must not be after to"}` |
| Tienda desconocida | 404 | `{"type":"about:blank","title":"Not Found","status":404,"detail":"unknown store ES-NOPE-999"}` |
| `/v1/meta/freshness` sin ninguna ejecución correcta todavía | 503 | `{"type":"about:blank","title":"Read model unavailable","status":503,"detail":"nothing has been loaded into the warehouse yet"}` |
| Cualquier `/v1/*` si el almacén nunca se ha podido leer (Snowflake inaccesible o sin `deploy`) | 503 | Mismo `title`; `detail`: `the warehouse has not been read successfully yet` |

Los parámetros inválidos ganan a una tienda desconocida (400 antes que 404). Si el almacén se lee bien pero aún no tiene ninguna ejecución correcta, los endpoints de KPIs responden 200 con todos los días `has_data: false` (y 404 para cualquier tienda, porque no hay ninguna) y solo `freshness` da 503. `/health` responde 200 en todos los casos, de modo que `make api` devuelve el control aunque aún no haya datos.

## Cómo se recarga el dato

Sin consultas a Snowflake por petición. `KpiService` (`application/kpis/service.py`) mantiene un `Snapshot` inmutable y preagregado:

```mermaid
flowchart LR
    P["poller<br/>cada 120 s"] --> M{"loaded_at de<br/>PIPELINE_RUNS cambió?"}
    M -- "no" --> P
    M -- "sí" --> L["lee AGG_STORE_DAY, AGG_MODEL_COUNTRY_DAY, V_STORE_CURRENT"]
    L --> S["Snapshot nuevo"]
    S --> R["las peticiones lo consultan, sin I/O"]
```

1. Al arrancar se intenta una carga antes de aceptar peticiones. Si falla no detiene la app: responde 503 y el poller se recupera solo.
2. Cada 120 s (`poll_interval`) un hilo lee una fila: la más reciente de `GOLD.PIPELINE_RUNS` con `STATUS = 'SUCCESS'` (`ORDER BY FINISHED_AT DESC LIMIT 1`). El marcador se lee antes que los datos, así que una carga que llegue entre medias la recoge la siguiente vuelta.
3. Si `loaded_at` cambió, carga las tablas enteras y construye un `Snapshot` nuevo. En `/v1/products/top` se usan sumas acumuladas por modelo y país: un periodo cualquiera son dos bisecciones y una resta.
4. El `Snapshot` se sustituye de una vez; ninguna petición ve un estado a medias.

### Frescura

El contrato exige datos nuevos como mucho 5 minutos después de un `run-day`. La cota real es **120 s de sondeo más lo que tarde en construirse el snapshot**. Con `python -m retail api` hay `min(4, nº de CPU)` procesos de uvicorn y cada uno tiene su propio snapshot y su propio poller; durante esa ventana dos peticiones consecutivas pueden ser atendidas por procesos con datos de cargas distintas. Cada poller hace una consulta ligera por sondeo y solo recarga las tablas cuando hay una ejecución nueva. El intervalo es de 120 s y no de 30 s por coste: cada sondeo abre una sesión, y con cinco procesos (cuatro de la API y el MCP) cada 30 s el warehouse, con `AUTO_SUSPEND = 60`, no llegaba a suspenderse nunca mientras el stack estuviera levantado. Con 120 s la cota de frescura sigue por debajo de los 5 minutos del contrato.

## Dashboard

Vite, TypeScript y React (`web/`), servido por nginx en el puerto 80 del contenedor (8080 en el host, `make web`). nginx sirve la SPA y reenvía `/api/` a `api:5000` quitando el prefijo, de modo que el navegador solo habla con su propio origen y no hace falta CORS.

- Los tipos de `web/src/api/schema.d.ts` se generan desde `contracts/serving-api.yaml` (`npm run gen:api`); no se escriben a mano.
- Solo habla con `/v1/*` a través de un cliente (`api/client.ts`) y hooks de TanStack Query (`api/hooks.ts`). La URL base sale de `VITE_API_BASE_URL` y por defecto es `/api` (`config.ts`).
- Los componentes son presentacionales. `QueryBoundary` decide en un único sitio entre carga, error, vacío y datos. Las gráficas (Recharts) se cargan en diferido.

### Vistas

| Vista | Contenido | Datos |
|---|---|---|
| Cabecera | Insignia "Data up to D" y "Loaded AAAA-MM-DD HH:MM UTC" | `/v1/meta/freshness` |
| Filtros | País, `From` y `To`. Rango inicial: los 28 días hasta `last_business_date`. Valida orden y 92 días antes de llamar a la API | |
| Country KPIs | Tarjetas Sales, Returns, Tickets y Units; gráficas de ventas y devoluciones diarias en EUR; tabla diaria | `/v1/kpis/daily` |
| Store KPIs | Selector de tienda del país; tarjetas de ventas local y EUR, tickets, unidades y tasa de devolución; gráfica diaria en moneda local | `/v1/stores`, `/v1/stores/{code}/kpis` |
| Top products | Selector de límite (5, 10, 20, 50); tabla de ranking, modelo, familia, unidades y ventas en EUR | `/v1/products/top` |

### Estados

| Estado | Qué se ve |
|---|---|
| Cargando | Esqueleto con `role="status"` y `aria-busy` |
| Error | Bloque `role="alert"` con `title` y `detail` del `problem+json` y botón Retry. Una respuesta que no es `problem+json` (por ejemplo un 502 de nginx) muestra solo el texto de estado |
| Vacío | "No data for this period" si ningún día tiene `has_data`; "No products sold in this period" en top; "Select a store to see its KPIs" hasta elegir tienda; los días sin datos de la tabla diaria muestran "No data" |
| Sin carga inicial | Si `/v1/meta/freshness` da 503, solo se muestra "No data yet" con el botón "Check again"; el 503 se trata como situación esperada |

El dashboard no se refresca solo: las consultas no se repiten por intervalo ni al recuperar el foco (`staleTime` de 60 s, `refetchOnWindowFocus: false`, un reintento). Tras un `run-day`, recarga la página. Los textos de la interfaz están en inglés.

Los tests del dashboard (117) cubren cliente, hooks, estados, accesibilidad y formato; se ejecutan con `npm test` dentro de `web/` y no se han vuelto a ejecutar al escribir este documento.
