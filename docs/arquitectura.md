# Arquitectura

Cómo está organizado el código, qué regla de dependencias lo gobierna, cómo se hace cumplir y cómo se despliega en contenedores. Las decisiones de producto están en el [README](../README.md); el modelo de datos, en [modelo-de-datos.md](modelo-de-datos.md); cómo se ejecuta, en [operacion.md](operacion.md).

`docs/referencia/plan.md` es el plan histórico: describe el diseño inicial; la estructura final, con puertos como clases abstractas, está en este documento y en [`AGENTS.md`](../AGENTS.md).

## Estructura: hexagonal ligera

El dominio y los casos de uso dependen solo de puertos abstractos; la infraestructura (Snowflake, Kafka, HTTP, dbt) los implementa y queda fuera de la cadena de dependencias. Dentro de ella, `entrypoints`, `application`, `ports` y `domain` forman niveles ordenados que solo miran hacia dentro.

```mermaid
flowchart TB
    E["entrypoints<br/>cli, pipeline, stream, reconcile, api"]
    A["application<br/>ingest, enrichment, kpis, reconcile"]
    P["ports<br/>clases abstractas"]
    D["domain<br/>reglas puras"]
    I["infrastructure<br/>snowflake, kafka, source_http, dbt"]
    E --> A --> P --> D
    A --> D
    I -. "implementa" .-> P
    I --> D
    E -. "cablea" .-> I
```

La dependencia solo apunta hacia dentro: `entrypoints > application > ports > domain`. `infrastructure` implementa los puertos y puede usar `domain`, pero nunca importa `application` ni `entrypoints`. dbt (`dbt/`, `sql/`) y el dashboard (`web/`) quedan fuera de las capas.

| Carpeta (`src/retail/`) | Qué contiene | Reglas |
|---|---|---|
| `entrypoints/` | `cli.py` (despachador de `python -m retail`), `pipeline.py` (deploy, backfill, run-day), `stream.py`, `reconcile.py`, `api.py` | Arrancan el proceso y cablean piezas (`_wiring_from_env`). Códigos de salida. Sin lógica de negocio |
| `application/` | `ingest/` (cargas a bronze y casos de uso), `enrichment/` (bucle del stream), `kpis/` (snapshot en memoria y servicio), `reconcile.py` | Casos de uso. Dependen de `domain` y `ports` |
| `ports/` | `events.py`, `source.py`, `warehouse.py`, `reading.py` | Interfaces del I/O externo |
| `domain/` | `models.py`, `tickets.py`, `parsing.py`, `products.py`, `stores.py`, `fx.py`, `calendar.py`, `versioning.py`, `enrichment.py`, `pii.py`, `reconcile.py` | Reglas puras y modelos. Sin I/O |
| `infrastructure/` | `snowflake/`, `kafka/`, `source_http/`, `dbt/` | Adaptadores. Cada tecnología es independiente de las demás |
| `config.py` | `SnowflakeSettings`, `SourceSettings`, `KafkaSettings` | Único módulo que lee variables de entorno |

Hay un `Settings` por sistema externo: el stream no necesita credenciales de Snowflake y no las pide.

## Puertos como clases abstractas

Un puerto es una `ABC` con métodos `@abstractmethod`, y cada adaptador la hereda de forma explícita. Si falta un método, el adaptador no se puede construir: el error aparece al instanciar y no en la primera llamada.

Solo hay puerto donde hay I/O externo y algún test necesita un doble. El resto son funciones.

| Puerto | Adaptador real | Doble de test |
|---|---|---|
| `EventStream` | `KafkaEventStream` | `InMemoryConsumer` |
| `EventPublisher` | `KafkaEventPublisher` | `InMemoryBus` |
| `TopicReader` | `KafkaTopicReader` | `InMemoryBus` |
| `RejectionSink` | `KafkaRejectionSink` | `InMemoryRejectionSink` |
| `Metrics` | `PrometheusMetrics` | `InMemoryMetrics` |
| `SourceClient` | `HttpSourceClient` | `FakeSource` |
| `WarehouseWriter` | `SnowflakeWarehouse` | `InMemoryWarehouse` |
| `Transformer` | `DbtTransformer` | `RecordingTransformer` |
| `SalesLineReader` | `SnowflakeSalesLines` | `FakeReader` |
| `KpiReadModel` | `SnowflakeKpiReadModel` | `FakeKpiReadModel` |

Un puerto y su adaptador, tal como están en el código:

`src/retail/ports/events.py`

```python
class EventPublisher(ABC):
    @abstractmethod
    def publish(
        self, topic: str, key: str, value: bytes, headers: Mapping[str, bytes] | None = None
    ) -> None: ...
```

`src/retail/infrastructure/kafka/producer.py`

```python
class KafkaEventPublisher(EventPublisher):
    def __init__(self, producer: Any) -> None:
        self._producer = producer
        self._failures: list[KafkaError] = []
```

`tests/fakes/bus.py`

```python
class InMemoryBus(EventPublisher):
```

## Cómo se hace cumplir

**1. `import-linter`** (`lint-imports`, configurado en `pyproject.toml`, parte de `make test` y de `make dev-test`). Seis contratos; si uno se rompe, falla el build:

| Contrato | Tipo | Qué prohíbe |
|---|---|---|
| Layers: entrypoints > application > ports > domain | `layers` | Que una capa interior importe una exterior |
| Inner layers never import infrastructure | `forbidden` | `domain`, `ports` y `application` importando `retail.infrastructure` |
| Infrastructure does not depend on application or entrypoints | `forbidden` | `infrastructure` importando `application` o `entrypoints` |
| Infrastructure technologies are independent of each other | `independence` | `snowflake`, `kafka`, `source_http` y `dbt` importándose entre sí |
| Inner layers use no I/O libraries | `forbidden` | `snowflake`, `confluent_kafka`, `fastapi`, `httpx`, `uvicorn`, `dbt`, `requests` en `domain`, `ports` y `application` |
| Inner layers do not read configuration | `forbidden` | `retail.config` en `domain`, `ports` y `application` |

`pyproject.toml` (el cuarto contrato):

```toml
[[tool.importlinter.contracts]]
name = "Infrastructure technologies are independent of each other"
type = "independence"
modules = ["retail.infrastructure.snowflake", "retail.infrastructure.kafka", "retail.infrastructure.source_http", "retail.infrastructure.dbt"]
```

`tests/test_architecture.py` ejecuta `lint-imports` desde pytest y exige que los seis nombres aparezcan como `KEPT`: una configuración vacía también termina con código 0 y así no pasaría desapercibida.

Salida real de `uv run lint-imports` en esta rama:

```text
Layers: entrypoints > application > ports > domain KEPT
Inner layers never import infrastructure KEPT
Infrastructure does not depend on application or entrypoints KEPT
Infrastructure technologies are independent of each other KEPT
Inner layers use no I/O libraries KEPT
Inner layers do not read configuration KEPT

Contracts: 6 kept, 0 broken.
```

**2. `tests/test_ports.py`** fija que cada adaptador hereda su puerto y no deja ningún método abstracto. Son siete casos parametrizados:

```python
@pytest.mark.parametrize(("adapter", "port"), IMPLEMENTATIONS, ids=lambda c: c.__name__)
def test_the_adapter_inherits_its_port_and_implements_all_of_it(adapter, port):
    assert issubclass(adapter, port)
    assert not inspect.isabstract(adapter), sorted(adapter.__abstractmethods__)
```

**3. Configuración en un solo sitio.** `grep -rn "os.environ\|os.getenv" src` solo encuentra `src/retail/config.py`. dbt lee las mismas variables `SNOWFLAKE_*` con `env_var()` en `dbt/profiles.yml`, `dbt/macros/schema.sql` y `dbt/models/sources.yml`, porque corre como subproceso.

## Dónde se cablea

Los adaptadores solo se construyen en `entrypoints/`. `pipeline.py` y `reconcile.py` reciben un `Wiring` con fábricas (`Callable[[], Port]`): cada comando importa y construye solo lo que usa, y los tests inyectan dobles sin tocar el resto.

`src/retail/entrypoints/pipeline.py`

```python
@dataclass(frozen=True, slots=True)
class Wiring:
    """Factories, so a command only builds (and only needs the settings of) what it uses."""

    source: Callable[[], SourceClient]
    stream: Callable[[], EventStream]
    warehouse: Callable[[], WarehouseWriter]
    transformer: Callable[[], Transformer]
```

`DbtTransformer` ejecuta `dbt run` en un subproceso (la API Python de dbt no se documenta como estable) con `--target-path` y `--log-path` en un directorio temporal, porque la imagen es de solo lectura. No ejecuta los tests de dbt en tiempo de ejecución.

## Topología en ejecución

Todo corre en Docker salvo `make dev-*`. El origen y Kafka vienen del kit (`docker-compose.yaml`, `make source`); nuestros servicios están en `compose.app.yaml` (proyecto `de-app`) y comparten una imagen Python (`retail-app`, objetivo `runtime` del `Dockerfile`) cuyo comando elige el rol.

```mermaid
flowchart LR
    subgraph kit["Kit: make source"]
        SRC["source-system<br/>:3001"]
        RP[("redpanda<br/>:19092 / :29092")]
    end
    subgraph app["compose.app.yaml: proyecto de-app"]
        JOB["job<br/>deploy, backfill, run-day, reconcile"]
        STR["stream"]
        API["api<br/>:5000"]
        WEB["web nginx<br/>:8080"]
    end
    SF[("Snowflake")]
    SRC -- "publica" --> RP
    JOB -- "HTTP" --> SRC
    JOB -- "consume" --> RP
    JOB -- "bronze + dbt run" --> SF
    STR -- "reloj, tiendas, FX" --> SRC
    STR -- "consume tickets y catálogo, publica sales.enriched" --> RP
    API -- "lee GOLD cada 120 s" --> SF
    WEB -- "proxy /api/" --> API
```

| Servicio | Perfil / modo | Habla con | Credenciales Snowflake |
|---|---|---|---|
| `job` | perfil `jobs`, `run --rm` | origen HTTP, Kafka, Snowflake (y dbt dentro del mismo contenedor) | Sí (clave montada en `/run/secrets/rsa_key.p8`) |
| `test` | perfil `jobs`, objetivo `dev` | nada externo | No |
| `stream` | `up -d`, `restart: unless-stopped` | origen HTTP y Kafka | No |
| `api` | `up -d --wait`, healthcheck `/health` | Snowflake | Sí |
| `web` | `up -d --wait`, depende de `api` sano | `api:5000` (nginx, `/api/` sin prefijo) | No |

Desde un contenedor, `localhost` es el propio contenedor. Por eso `config.py` usa `SOURCE_BASE_URL_DOCKER` y `KAFKA_BOOTSTRAP_SERVERS_DOCKER` cuando `RETAIL_IN_DOCKER=1` (lo fija el `Dockerfile`), y `compose.app.yaml` añade `host.docker.internal:host-gateway` a los servicios que salen al host.

Los grupos de consumo llevan el prefijo `KAFKA_GROUP_PREFIX`:

| Grupo | Quién | Commit |
|---|---|---|
| `ingest` | `job` (backfill, run-day) | Sí, tras insertar el lote en bronze |
| `enrichment` | `stream`, tickets | Sí, en cada ciclo tras el `flush`, por partición hasta la línea más antigua que aún puede cambiar |
| `enrichment-catalog` | `stream`, catálogo | Nunca: se reproduce entero en cada arranque |
| `enrichment-restore` | `stream`, lectura de `sales.enriched` al arrancar | Nunca: lee por asignación (`assign`), sin unirse al grupo |
| `reconcile-<8 hex>` | `reconcile` | Nunca |

**Qué reproduce un reinicio del stream.** Una línea "aún puede cambiar" si su día no está asentado (fecha del evento + 1 >= `as_of` del reloj) o si espera a que su SKU llegue al catálogo. En cada ciclo, después del `flush`, cada partición de `pos-a.tickets` se confirma hasta el primer mensaje con una línea así, y entera si no hay ninguna. Tras un reinicio (caída, `kill -9`, `SIGTERM` o `docker restart`) el grupo relee, por partición, desde esa línea hasta el final: en régimen normal, los tickets del último día o dos. Ninguna línea pendiente se pierde (at-least-once), y de lo releído solo se publica lo que cambió.

**Dónde vive el estado de versiones.** Al confirmar por partición, la relectura ya no incluye todas las versiones de una línea: una corrección (v2) confirmada puede quedar antes del punto de commit y una reentrega de la v1 después. Por eso cada mensaje de `sales.enriched` lleva en cabeceras Kafka la `version` y el `exported_at` de su línea (el valor JSON y su esquema no cambian), y al arrancar el stream lee `sales.enriched` de principio a fin (offsets finales tomados al empezar), antes de tratar ningún ticket y sin publicar nada. Por clave guarda, del último mensaje, la versión y un resumen (*digest*) del valor. Con eso: una versión más antigua que la conocida se descarta; la misma versión se vuelve a calcular (pudo publicarse con datos de referencia que ya cambiaron) y solo se publica si el valor es distinto. Un mensaje sin cabeceras (de una versión anterior del código) cuenta como versión desconocida, más antigua que cualquiera; un topic vacío o inexistente no da estado. Una línea que nunca se publicó (pendiente) no tiene estado y la reconstruye la relectura. Coste medido con el dataset de desarrollo: unos 200.000 mensajes en 2,5 s (~80.000 mensajes/s) y del orden de unos 400 bytes de memoria por línea (medido); crece con el topic y está marcado con `# shortcut:` en `application/enrichment/service.py` (siguiente paso: un topic de estado compactado por clave). Un consumidor muerto (`kill -9`) libera sus particiones al vencer `session.timeout.ms` (10 s); tras un reinicio la primera publicación llega a los ~12 s. Dos casos alargan la relectura: un SKU que nunca llega al catálogo fija su partición en esa línea (se ve en `retail_stream_pending_lines` y en el resumen), y si el conjunto de líneas no asentadas se llena (100.000) no se confirma nada hasta el siguiente reinicio.

Todos los consumidores se consultan (`poll`) en cada ciclo, también el del catálogo cuando ya está al día: librdkafka expulsa del grupo a un consumidor que pasa más de `max.poll.interval.ms` (5 min) sin consultar, y el reloj del origen puede estar parado más tiempo.

## Consecuencias asumidas

- `application` puede importar `domain` directamente sin pasar por `ports`: el contrato `layers` no es estricto.
- La API arranca 4 procesos como máximo (`min(4, nº de CPU)`); cada uno mantiene su propio snapshot y consulta Snowflake por su cuenta (ver [api-y-dashboard.md](api-y-dashboard.md)).
- El stream guarda en memoria una entrada por línea vista; está marcado con `# shortcut:` en `application/enrichment/service.py` y descrito en el [README](../README.md#límites-conocidos).
