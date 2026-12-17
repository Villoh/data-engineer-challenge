# Modelo de datos

Qué hay en cada capa de Snowflake, cómo se relacionan las tablas de gold, qué contiene `GOLD.V_SALES_LINES` y qué reglas impuso el dato. Los contratos completos viven en [bronze.md](referencia/bronze.md), [gold.md](referencia/gold.md) y [dbt.md](referencia/dbt.md); aquí solo se resumen. Para ejecutarlo, [operacion.md](operacion.md); para ver cómo se comprueba, [verificacion.md](verificacion.md).

Los esquemas se llaman `<SNOWFLAKE_SCHEMA_PREFIX>BRONZE`, `SILVER` y `GOLD`; con el prefijo vacío son simplemente `BRONZE`, `SILVER` y `GOLD`. Una única macro (`dbt/macros/schema.sql`) calcula el nombre en dbt; `connection.py` lo hace en Python.

## Flujo por capas

```mermaid
flowchart LR
    subgraph B["BRONZE: crudo, append-only, sin PII"]
        PA["POS_A_MESSAGES"]
        CM["CATALOG_MESSAGES"]
        PB["POS_B_LINES"]
        SS["STORE_SNAPSHOTS"]
        FX["FX_RATES"]
        CT["CONTROL_TOTALS"]
    end
    subgraph S["SILVER: tipado, deduplicado"]
        SA["stg_pos_a_lines"]
        SB["stg_pos_b_lines"]
        SC["stg_catalog_changes"]
        SSN["stg_store_snapshots"]
        SF["stg_fx_rates"]
        SR["stg_rejected_rows"]
    end
    subgraph G["GOLD: estrella y serving"]
        DS["dim_store SCD2"]
        DP["dim_product SCD2"]
        FR["fct_fx_rate"]
        FL["fct_sales_line"]
        V["V_SALES_LINES"]
        AG["agg_store_day<br/>agg_model_country_day<br/>v_store_current"]
    end
    PA --> SA
    PB --> SB
    CM --> SC
    SS --> SSN
    FX --> SF
    PA --> SR
    SSN --> DS
    SC --> DP
    SF --> FR
    SA --> FL
    SB --> FL
    DS --> FL
    DP --> FL
    FR --> FL
    FL --> V
    FL --> AG
    CT -. "solo conciliación" .-> AG
```

| Capa | Quién escribe | Cómo |
|---|---|---|
| Bronze | Python (`WarehouseWriter.insert_new`) | Una tabla por fuente; las claves de la tabla de abajo hacen la carga idempotente |
| Silver y gold | dbt (`dbt run`, completo en cada `deploy` y `run-day`) | Reconstruye todo; absorbe sin lógica extra las líneas tardías |
| `GOLD.PIPELINE_RUNS` | Python (`record_run`) | Auditoría: dbt no la toca para no borrarla al reconstruir |

## Bronze

El DDL está en `sql/bronze/*.sql` (idempotente, `CREATE TABLE IF NOT EXISTS`). Los valores se guardan como `STRING` y se tipan en silver, para que un valor malo nunca bloquee una carga. Todas las tablas llevan `_LOADED_AT`.

| Tabla | Clave de idempotencia | Fuente |
|---|---|---|
| `POS_A_MESSAGES` | `KAFKA_TOPIC, KAFKA_PARTITION, KAFKA_OFFSET` | Topic `pos-a.tickets` (JSON en `RAW_VALUE`, sin `customer`) |
| `CATALOG_MESSAGES` | igual | Topic `catalog.products` |
| `POS_B_LINES` | `SOURCE_FILE, ROW_NO` | CSV `;` gzip de `/v1/exports`, con `SOURCE_SHA256` |
| `STORE_SNAPSHOTS` | `SNAPSHOT_DATE, STORE_CODE` | `/v1/stores/snapshot`, un día |
| `FX_RATES` | `RATE_DATE, CURRENCY` | `/v1/fx-rates` |
| `CONTROL_TOTALS` | `BUSINESS_DATE, STORE_CODE` | `/v1/control-totals` |
| `REJECTS` | `SOURCE, REF` | Mensajes de Kafka que el parser de dominio rechaza (con motivo) |

`insert_new` carga el lote en una tabla temporal y hace un solo `INSERT ... WHERE NOT EXISTS`: un fallo no deja nada a medias y repetir la carga inserta 0 filas.

## Silver

| Modelo | Hace |
|---|---|
| `stg_pos_a_parsed` (vista) | Una fila por línea de cada mensaje que es un ticket. Marca `is_valid` e `is_latest` en vez de descartar |
| `stg_pos_a_lines` | Última versión de cada `(ticket_id, line_no)`, `qty <> 0`, valores positivos, día de negocio en la zona de la tienda |
| `stg_pos_b_parsed` (vista) y `stg_pos_b_lines` | Lo mismo para pos-b; deshace el intercambio `gross`/`net` por fila |
| `stg_catalog_changes` | Eventos del catálogo tipados y sin duplicados (`sku, seq`) |
| `stg_store_snapshots`, `stg_fx_rates` | Tipado; solo cotizaciones `> 0` |
| `stg_rejected_rows` | Todo lo que silver rechaza, con `source`, `ref` y `reason` (`MALFORMED_JSON`, `NOT_A_TICKET`, `MISSING_FIELD`, `INVALID_VALUE`, `UNKNOWN_STORE`, `ZERO_QUANTITY`) |

Nada desaparece en silencio: los tests `assert_pos_a_messages_accounted` y `assert_pos_b_rows_accounted` exigen que cada fila de bronze acabe parseada o rechazada.

## Gold: estrella

```mermaid
erDiagram
    DIM_STORE ||--o{ FCT_SALES_LINE : "store_code y versión vigente"
    DIM_PRODUCT ||--o{ FCT_SALES_LINE : "sku y versión vigente"
    FCT_FX_RATE ||--o{ FCT_SALES_LINE : "currency y business_date"
    FCT_SALES_LINE ||--|| V_SALES_LINES : "14 columnas del contrato"
    FCT_SALES_LINE ||--o{ AGG_STORE_DAY : "agrega"
    FCT_SALES_LINE ||--o{ AGG_MODEL_COUNTRY_DAY : "agrega"
    DIM_STORE ||--o{ V_STORE_CURRENT : "versión actual"
    DIM_STORE {
        string store_code
        date valid_from
        date valid_to
        string region
    }
    DIM_PRODUCT {
        string sku
        timestamp valid_from
        timestamp valid_to
        string family
        number list_price_eur
    }
    FCT_FX_RATE {
        string currency
        date rate_date
        number units_per_eur
    }
    FCT_SALES_LINE {
        string ticket_id
        number line_no
        string line_type
        date business_date
        number net_amount_eur
    }
```

El grano de `fct_sales_line` es `(ticket_id, line_no)`; incluye pos-a y pos-b. Los objetos de serving (`AGG_STORE_DAY`, `AGG_MODEL_COUNTRY_DAY`, `V_STORE_CURRENT`, `PIPELINE_RUNS`) tienen nombres y columnas fijos en mayúsculas ([gold.md](referencia/gold.md)); los lee la API ([api-y-dashboard.md](api-y-dashboard.md)). Hay una fila por tienda y día (o país, modelo y día) solo donde hay actividad: la API rellena los días vacíos.

### `GOLD.V_SALES_LINES`, columna a columna

Es una vista sobre `fct_sales_line` con exactamente las 14 columnas de `contracts/contract.json`, en este orden.

| Columna | Valor | De dónde sale |
|---|---|---|
| `TICKET_ID`, `LINE_NO` | Ticket y línea en el origen | El mensaje (pos-a) o la fila del CSV (pos-b) |
| `LINE_TYPE` | `SALE` o `RETURN` | pos-a: `ticket_type`; pos-b: signo de `qty` |
| `BUSINESS_DATE` | Fecha local de la tienda | pos-a: `ts` UTC convertido a la zona de la tienda; pos-b: fecha de `local_datetime` |
| `STORE_CODE` | La tienda | El ticket o la fila |
| `REGION` | Región vigente el día de negocio | `dim_store` |
| `SKU` | El producto | La línea |
| `FAMILY`, `LIST_PRICE_EUR` | Familia y precio de tarifa vigentes en el instante de la venta | `dim_product` |
| `CHANNEL` | `STORE` u `ONLINE` | pos-a: campo `channel`, `STORE` si falta; pos-b: siempre `STORE` |
| `QUANTITY` | Unidades, en positivo | `abs(qty)` |
| `NET_AMOUNT_LOCAL` | Neto sin impuestos, en positivo, 2 decimales | `abs(net_amount)` (pos-b ya con el intercambio deshecho) |
| `CURRENCY` | Moneda de la tienda | La línea |
| `NET_AMOUNT_EUR` | `ROUND(net_local / rate, 2)` | `fct_fx_rate` del día de negocio |

## SCD2 y cotizaciones

| Dimensión | Cómo se versiona | Qué versión se aplica |
|---|---|---|
| `dim_store` | Una versión nueva cuando cambia cualquier atributo entre snapshots diarios (hash de la fila). `valid_from` incluido, `valid_to` excluido | La última con `valid_from <=` día de negocio |
| `dim_product` | Eventos del catálogo ordenados por `(changed_at, seq)`; `seq` no es monótono con `changed_at`. Un `D` cierra la versión y no abre otra | La última con `valid_from <=` instante de la venta |
| `fct_fx_rate` | Una fila por moneda y día natural con la última cotización publicada hasta ese día (EUR = 1) | La del día de negocio |

La misma lógica existe dos veces, en SQL (`fct_sales_line.sql`) y en Python (`domain/stores.py`, `domain/products.py`, `domain/fx.py`), y `make reconcile` compara los dos resultados ([verificacion.md](verificacion.md)).

**Venta antes de la primera versión.** Si no hay versión anterior a la venta, se toma la primera; tras un borrado, la última conocida. Solo se descarta lo que no tiene historia (un SKU nunca visto, una moneda sin cotización anterior al día).

## Reglas que impuso el dato

Medidas sobre el dataset de desarrollo (`source-system/data`, 42 días: 2026-10-01 a 2026-11-11) con un script local que no toca ningún servicio. Las cifras marcadas "README" son las medidas del autor en [README.md](../README.md).

| Regla | Evidencia | Dónde | Test |
|---|---|---|---|
| **pos-b v4.2 intercambia `gross_amount` y `net_amount`** | El aviso del origen es del 2026-10-12. De 152.586 filas de pos-b, 640 tienen importes a cero; de las 39.542 anteriores al 10-12 ninguna cumple `gross + tax = net` y las 112.404 desde esa fecha lo cumplen todas. Ignorarlo infla las ventas ~20 % (README) | `stg_pos_b_parsed.sql`: se detecta por fila, nunca por fecha | `pos_b_parsed_detects_swapped_amount_columns_per_row` |
| Importes como número o como cadena; coma o punto | 178.193 de 346.809 líneas de los mensajes de pos-a traen `net_amount` como cadena; 70.329 filas de pos-b usan coma decimal | `domain/parsing.py`, macro `to_amount` | `pos_a_parsed_reads_amounts_published_as_strings`, `pos_b_parsed_reads_decimal_comma_and_dot_by_value` |
| JSON truncado y `HEARTBEAT` | 11 mensajes truncados y 3 latidos entre 164.457 mensajes de `pos-a.tickets` | `parse_ticket` devuelve `Rejection` con motivo; bronze lo guarda y `REJECTS` lo cuenta | `pos_a_parsed_skips_messages_that_are_not_tickets` |
| Versión 2 y reentregas | 360 mensajes con `version = 2`. Gana la mayor versión, con empate la última exportación | `domain/versioning.py`, `is_latest` en silver | `pos_a_parsed_marks_the_latest_version_of_each_line` |
| `qty = 0` | 1.279 líneas en pos-a y 640 filas en pos-b | Se excluyen de silver; silver las cuenta como `ZERO_QUANTITY` | `pos_a_lines_normalizes_returns_and_drops_what_does_not_count` |
| Cruce de medianoche UTC / tienda | 11 % de los mensajes cambia de día (README). `ts = 2026-10-02T02:20:23Z` en `America/Mexico_City` es el 2026-10-01 | `domain/calendar.py`, `convert_timezone` | `pos_a_lines_business_date_is_the_local_date_of_the_store` |
| FX solo en días laborables | Sin cotización el 2026-10-03 (sábado): se usa la del viernes 10-02 (19,7370 MXN/EUR) | `domain/fx.py`, `fct_fx_rate` | `fx_rate_fills_weekends_as_of_and_runs_to_the_last_business_date` |
| Región de la tienda en la venta | `ES-BCN-001` pasa de `IBERIA-NORTE` a `IBERIA-ESTE` el 2026-10-19 | `dim_store` | `fct_sales_line_takes_the_region_in_force_at_the_business_date` |
| Precio y familia en la venta | `295872-800-M` baja de 49,95 a 34,95 el 2026-10-19 a las 06:00Z. Nuevas familias el 10-24 | `dim_product` | `fct_sales_line_takes_family_and_price_in_force_at_the_sale_instant` |
| Venta anterior al alta del SKU | 263 ventas (README). Fixture `sale_before_catalog_insert` | `product_for_sale`, `fct_sales_line.sql` | `fct_sales_line_never_drops_a_sale_for_a_late_arriving_product` |
| Borrado de catálogo | Descatalogación el 2026-11-05 (`op = "D"`, p. ej. `819680-700-45`) | `dim_product` cierra la versión | `dim_product_delete_closes_the_version_and_keeps_the_history` |
| Tienda sin historia | `XX-TST-999`: 1.050 mensajes de una línea en pos-a, en ningún snapshot ni control total | Se rechaza como `UNKNOWN_STORE` | `rejected_rows_counts_every_reason_without_losing_rows` |
| PII | 48.770 de 164.443 mensajes de ticket (30 %) llevan email de cliente; pos-b trae `loyalty_email` | `domain/pii.py` y la lista de columnas de `source_loaders.py` | `tests/unit/test_pii.py` |
| Líneas tardías | ~2 % llega 1 a 5 días después (README) | Reconstrucción completa de silver y gold en cada ejecución | `make reconcile` |

### Ejemplo: de la fila al euro

Fila de pos-b del export posterior a la v4.2 (`tests/fixtures/pos_b/export_after_v42.csv`):

```text
03526102700074;3;PT-BRG-001;2026-10-27 16:55:11;108504-700-L;1;40,95;0,00;33,29;40,95;7,66;EUR;
```

`gross_amount = 33,29`, `net_amount = 40,95`, `tax_amount = 7,66`. Como `33,29 + 7,66 = 40,95`, las columnas están intercambiadas y el neto real es 33,29. Con moneda EUR la cotización es 1, así que `NET_AMOUNT_EUR = 33.29`.

Ticket de pos-a del fixture `sale_saturday_mx` (sábado 2026-10-03, México): `net_amount = 1412.93` MXN, cotización del viernes 19,7370, `1412.93 / 19.7370 = 71.59` EUR (medio hacia arriba, una sola vez por línea).

### Lo que no se ha podido contrastar

- Los importes en EUR no tienen referencia independiente: los totales de control están en moneda local ([dbt.md](referencia/dbt.md)).
- Se asume que la zona horaria de una tienda no cambia; se toma del último snapshot.
- En pos-b un duplicado no tiene versión: gana la última exportación y después la fila posterior.
- `XX-TST-999` aparece en 1.050 mensajes de pos-a del dataset de desarrollo (comprobado en `SILVER.STG_REJECTED_ROWS`: 1.050 rechazos `UNKNOWN_STORE`). Una cifra anterior de 1.360 era errónea.
