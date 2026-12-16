# Bronze contract

Shared by `dbt` (DDL in `sql/bronze/`, silver models) and `ingest` (loaders). Owned by the lead: changes go through `CONTRACT-CHANGE`.

## Conventions

- Schema `<SNOWFLAKE_SCHEMA_PREFIX>BRONZE`. The runner executes `CREATE SCHEMA IF NOT EXISTS` and `USE SCHEMA`, then every `sql/bronze/*.sql` in filename order. Files use **unqualified, idempotent** DDL (`CREATE TABLE IF NOT EXISTS`).
- Bronze keeps raw values as `STRING` unless noted: parsing, decimal commas and type casts happen in silver, so a bad value never blocks a load.
- Every table has `_LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()`.
- Loads go through `WarehouseWriter.insert_new(table, rows, key)`: rows whose key already exists are skipped (idempotent).
- **No PII reaches Snowflake.** `customer` (pos-a) and `loyalty_email` (pos-b) are removed before loading. For messages that are not valid JSON, any `"email":"..."` fragment is redacted.

## Tables

| Table | Key | Columns (all STRING unless noted) |
|---|---|---|
| `POS_A_MESSAGES` | `KAFKA_TOPIC, KAFKA_PARTITION, KAFKA_OFFSET` | `KAFKA_TOPIC`, `KAFKA_PARTITION` NUMBER, `KAFKA_OFFSET` NUMBER, `KAFKA_KEY`, `KAFKA_TIMESTAMP_MS` NUMBER, `SCHEMA_VERSION` (header), `RAW_VALUE` (the JSON text, PII removed) |
| `CATALOG_MESSAGES` | same | same columns as `POS_A_MESSAGES` |
| `POS_B_LINES` | `SOURCE_FILE, ROW_NO` | `SOURCE_FILE`, `SOURCE_SHA256`, `EXPORT_DATE` DATE, `ROW_NO` NUMBER, `TICKET_ID`, `LINE_NO`, `STORE_CODE`, `LOCAL_DATETIME`, `SKU`, `QTY`, `UNIT_PRICE`, `DISCOUNT`, `GROSS_AMOUNT`, `NET_AMOUNT`, `TAX_AMOUNT`, `CURRENCY` (no loyalty email) |
| `STORE_SNAPSHOTS` | `SNAPSHOT_DATE, STORE_CODE` | `SNAPSHOT_DATE` DATE, `STORE_CODE`, `NAME`, `COUNTRY_CODE`, `CITY`, `CURRENCY`, `TIMEZONE`, `POS_SYSTEM`, `REGION`, `FORMAT`, `OPENED_ON` DATE |
| `FX_RATES` | `RATE_DATE, CURRENCY` | `RATE_DATE` DATE, `CURRENCY`, `UNITS_PER_EUR` NUMBER(18,8) |
| `CONTROL_TOTALS` | `BUSINESS_DATE, STORE_CODE` | `BUSINESS_DATE` DATE, `STORE_CODE`, `CURRENCY`, `TICKETS` NUMBER, `SALES_UNITS` NUMBER, `SALES_NET` NUMBER(18,2), `RETURNS_UNITS` NUMBER, `RETURNS_NET` NUMBER(18,2) |
| `REJECTS` | `SOURCE, REF` | `SOURCE` (`pos-a.tickets`, `catalog.products`, `pos-b`), `REF` (`topic:partition:offset` or `file:row`), `REASON` (a `RejectReason`), `DETAIL`, `REJECTED_AT` TIMESTAMP_NTZ |

## Gold audit table (written by Python, created by dbt/sql)

`GOLD.PIPELINE_RUNS`: one row per run of `backfill` / `run-day`: `RUN_ID`, `KIND`, `FROM_DATE`, `TO_DATE`, `LAST_BUSINESS_DATE`, `STARTED_AT`, `FINISHED_AT`, `STATUS`. The API's `/v1/meta/freshness` is the newest `SUCCESS` row (`loaded_at` = `FINISHED_AT`).

## Semantic hypotheses (validate with control totals, W8)

- `BUSINESS_DATE` of a pos-a line is the date of `ts` in the store's timezone; for pos-b it is the date of `LOCAL_DATETIME`.
- **No sale is ever dropped for lack of a dimension row.** A line sold before the first catalog insert of its SKU (late-arriving dimension) takes the attributes of the first insert; a line sold after a delete takes the last known version; the same for stores before their first snapshot. Only a SKU or store with no history at all is excluded (and counted).
- Store attributes (region) at the business date come from the daily snapshots; product attributes (family, list price) come from the catalog at the event instant.
- `NET_AMOUNT_*` uses the source `net_amount` (already net of discount and tax). Lines with quantity 0 are excluded.
- **pos-b swaps `GROSS_AMOUNT` and `NET_AMOUNT`** from the 2026-10-12 export (TPV v4.2). Detect it per row, never by date: if `GROSS_AMOUNT + TAX_AMOUNT = NET_AMOUNT` the columns are swapped and the real net is `GROSS_AMOUNT`. Bronze keeps the raw columns untouched; silver fixes it.
- pos-b decimals use a comma or a dot, per value (`44,95` or `10.99`).
