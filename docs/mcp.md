# Servidor MCP

Servidor [MCP](https://modelcontextprotocol.io) opcional que expone los KPIs de la API a asistentes de IA. Está en `http://localhost:7000/mcp` (transporte streamable HTTP) y se levanta con `make mcp`; `make stop` lo para junto con el resto. Código: `src/retail/entrypoints/mcp.py`. La API que refleja está en [api-y-dashboard.md](api-y-dashboard.md).

## Qué expone

Todas las herramientas son de solo lectura y sus descripciones y parámetros están en inglés para que un asistente las use sin adivinar. Fechas en `YYYY-MM-DD`, inclusivas, máximo 92 días; `country` es uno de `ES`, `FR`, `MX`, `PT`, `GB`.

| Herramienta | Parámetros | Equivale a | En el enunciado |
|---|---|---|---|
| `get_daily_kpis` | `country`, `date_from`, `date_to` | `GET /v1/kpis/daily` | Sí |
| `get_store_kpis` | `store_code`, `date_from`, `date_to` | `GET /v1/stores/{store_code}/kpis` | Sí |
| `get_top_products` | `country`, `date_from`, `date_to`, `limit` (1 a 50, 10 por defecto) | `GET /v1/products/top` | Sí |
| `get_freshness` | | `GET /v1/meta/freshness` | Sí |
| `list_stores` | `country` opcional | `GET /v1/stores` | Extra: un asistente no puede adivinar los códigos de tienda |

Además, el recurso `retail://data-model` (Markdown) resume el modelo de datos y las convenciones de dinero y moneda: importes netos, `*_eur` frente a `*_local`, devoluciones en positivo y aparte, fecha de negocio en la zona horaria de la tienda, `has_data`. El servidor lo menciona en sus `instructions`.

El resultado de una herramienta lleva el JSON dos veces: como texto (`content[0].text`) y como `structuredContent`. Son el mismo objeto que devuelve el endpoint equivalente.

### Ejemplo

Llamada JSON-RPC `tools/call` (cualquier cliente MCP la genera; aquí con `curl`, sin sesión):

```sh
curl -s localhost:7000/mcp -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' -d '{
  "jsonrpc":"2.0","id":1,"method":"tools/call",
  "params":{"name":"get_top_products","arguments":{"country":"ES","date_from":"2026-10-01","date_to":"2026-10-04","limit":2}}}'
```

`structuredContent` del resultado, igual que el cuerpo de `GET /v1/products/top?country=ES&from=2026-10-01&to=2026-10-04&limit=2`:

```json
{"country":"ES","from":"2026-10-01","to":"2026-10-04","items":[{"rank":1,"model_code":"M1","model_name":"Camisa","family":"CAMISAS","units":8,"sales_net_eur":160.0},{"rank":2,"model_code":"M2","model_name":"Abrigo","family":"ABRIGOS","units":2,"sales_net_eur":160.0}]}
```

(Datos del conjunto de ejemplo de los tests, no de Snowflake.)

## Errores

Un error de herramienta es un resultado con `isError: true` cuyo texto y `structuredContent` son el mismo problema (RFC 9457) que devuelve la API, sin trazas:

| Caso | `status` | `title` |
|---|---|---|
| País desconocido, fecha mal formada, falta un argumento, `limit` fuera de 1 a 50, `date_from` posterior a `date_to`, rango de más de 92 días | 400 | `Bad Request` |
| Tienda desconocida | 404 | `Not Found` |
| Nada cargado todavía en el warehouse | 503 | `Read model unavailable` |

El `detail` es el de la API; en los errores de validación la API antepone el lugar del argumento (`query.from: ...`) y la herramienta usa su nombre (`date_from: ...`). Un fallo inesperado devuelve un mensaje genérico (`Error executing tool ...`) y el detalle solo queda en el log del servidor.

## Cómo garantiza que el JSON es el mismo

- **Una sola fuente de verdad.** No hay lógica de KPIs en el MCP ni llama a la API por HTTP. Las herramientas y los endpoints llaman a las mismas funciones de `application/kpis/responses.py` sobre el mismo `KpiService`; los problemas salen de `application/kpis/errors.py`. El MCP codifica con el `jsonable_encoder` de FastAPI, el mismo que aplica la API.
- **Un snapshot en memoria.** Ninguna llamada consulta Snowflake. Se recarga cuando cambia `loaded_at`, con el mismo mecanismo (`KpiService.running`) y el mismo intervalo (120 s) que la API.
- **Los tests lo fijan.** `tests/contract/test_mcp_parity.py` alimenta un mismo snapshot a la API (FastAPI `TestClient`) y a las herramientas (cliente en memoria del SDK) y exige JSON idéntico en llamadas válidas, días sin datos, país sin datos, límite por defecto y por los extremos, y la frescura; y el mismo problema en cada caso de error (país o fecha inválidos, `from > to`, `limit` 0 y 51, tienda desconocida, 503 antes de la primera carga). Valida además las respuestas contra los esquemas de `contracts/serving-api.yaml`.
- **Verificación real** (una vez, de solo lectura, contra el `GOLD` del equipo): con el servidor local en `:7000` y la API en `:5000`, las 9 llamadas comparadas (las cuatro herramientas, `list_stores`, límite explícito, segundo país, tienda desconocida y rango invertido) devolvieron exactamente el mismo JSON y el mismo estado de error. El `selfcheck/` del kit no tiene sección de MCP.

## Seguridad

- **Solo lectura por construcción:** no hay nada que escribir; todas las herramientas llevan `readOnlyHint`. El proceso solo hace `SELECT` en `GOLD`, como la API.
- **Sin autenticación**, igual que la API. Límite conocido: quien llegue al puerto 7000 puede leer los KPIs. No hay datos personales en `GOLD`.
- **Protección contra DNS rebinding** (`HostOriginGuard`, sobre `/mcp`). El SDK trae una comprobación propia, pero solo admite una lista cerrada de nombres y la entrega se evalúa con un cliente ajeno que puede llegar como `host.docker.internal`, por IP o por el nombre del servicio de compose; un 421 ahí hace fallar la comprobación. El rebinding necesita un *nombre* que controla el atacante, así que las direcciones IP no son reenlazables. Regla:
  - `Host`: se acepta `localhost`, `host.docker.internal` y cualquier IP literal (v4 o v6), con cualquier puerto, más los nombres de `MCP_ALLOWED_HOSTS` (lista separada por comas, vacía por defecto). Cualquier otro nombre recibe **421**. Un nombre que solo empieza como una IP (`127.0.0.1.evil.example`) es un nombre y se rechaza.
  - `Origin`: solo lo envían los navegadores. Sin `Origin` se acepta (curl, SDKs, asistentes de escritorio). Con `Origin`, debe ser `localhost`, `127.0.0.1` o `[::1]` en cualquier puerto; cualquier otro recibe **403**.
- Escucha en `0.0.0.0` dentro del contenedor; compose lo publica como `7000:7000`.
- Si se accede por otro nombre (por ejemplo el del servicio de compose desde otro contenedor), defínelo antes de `make mcp`: `MCP_ALLOWED_HOSTS=mcp make mcp`.

## Cómo conectar un asistente

El servidor es sin estado (`stateless_http`) y responde JSON (`json_response`): no hay sesión que mantener y sirve igual a clientes que no hacen el `initialize`.

```json
{"mcpServers": {"retail-kpis": {"type": "http", "url": "http://localhost:7000/mcp"}}}
```

Esa es la forma de los clientes con transporte HTTP remoto (Claude Code: `claude mcp add --transport http retail-kpis http://localhost:7000/mcp`). Con el SDK de Python: `async with Client("http://localhost:7000/mcp") as client: await client.call_tool("get_freshness", {})`.

## Operación

- `make mcp` hace `docker compose up -d --build --wait mcp` con la misma guardia de clave que `make api`; vuelve cuando el healthcheck (`GET /health`, fuera del protocolo, solo liveness) pasa. Servicio `mcp` de `compose.app.yaml`: misma imagen, entorno, clave montada y `host.docker.internal` que `api`, `restart: unless-stopped`.
- Como la API, arranca aunque la primera carga falle y responde 503 hasta que el poller consigue leer el warehouse.
- Pruebas: `pytest` (paridad, HTTP y herramientas, sin Snowflake) y `pytest -m mcp_http` (humo con un servidor real en un puerto aleatorio y el cliente HTTP del SDK; fuera de `make test`).
- SDK: `mcp==2.3.0` (API 2.x: `MCPServer`, no `FastMCP` de la 1.x). Solo `entrypoints/mcp.py` puede importarlo; lo impone un contrato de `import-linter`.

## Límites

- Sin autenticación ni límite de tasa. Un solo proceso.
- Los esquemas de entrada son precisos, pero las herramientas no declaran `outputSchema`: la forma de la salida es la del contrato de la API.
- Los errores de validación nombran el argumento de la herramienta (`date_from`), no el de la API (`from`).
- La comprobación `Host` acepta cualquier IP: protege contra rebinding, no contra un cliente de red que alcance el puerto.
