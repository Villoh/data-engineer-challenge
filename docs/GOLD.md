# Gold serving contract

Read by the `api` agent (`infrastructure/snowflake/kpi_reader.py/`, port `ports/kpis.py`) and produced by the `dbt` agent (W6). Schema `<SNOWFLAKE_SCHEMA_PREFIX>GOLD`. Names and columns are uppercase and fixed; changes go through `CONTRACT-CHANGE`.
The star schema itself (`dim_*`, `fct_*`, `V_SALES_LINES`) is dbt's business; only these serving objects are a contract.

| Object | Columns | Port mapping |
|---|---|---|
| `AGG_STORE_DAY` (table) | `STORE_CODE`, `BUSINESS_DATE` DATE, `TICKETS` NUMBER(18,0), `SALES_UNITS` NUMBER(18,0), `SALES_NET_LOCAL` NUMBER(18,2), `SALES_NET_EUR` NUMBER(18,2), `RETURNS_UNITS` NUMBER(18,0), `RETURNS_NET_LOCAL` NUMBER(18,2), `RETURNS_NET_EUR` NUMBER(18,2) | `StoreDayAgg` |
| `AGG_MODEL_COUNTRY_DAY` (table) | `COUNTRY_CODE`, `MODEL_CODE`, `MODEL_NAME`, `FAMILY`, `BUSINESS_DATE` DATE, `UNITS` NUMBER(18,0), `SALES_NET_EUR` NUMBER(18,2) | `ModelDayAgg` |
| `V_STORE_CURRENT` (view) | `STORE_CODE`, `COUNTRY_CODE`, `CURRENCY`, `REGION` | `StoreInfo` |
| `PIPELINE_RUNS` (table, see BRONZE.md) | `RUN_ID`, `KIND`, `FROM_DATE`, `TO_DATE`, `LAST_BUSINESS_DATE`, `STARTED_AT`, `FINISHED_AT`, `STATUS` | `Freshness` |

Rules:
- One row per (store, day) / (country, model, day) **only where there is activity** (a SALE or RETURN line). The API pads the missing days; `has_data` means "a row exists".
- `TICKETS` counts distinct tickets with at least one SALE line. A ticket belongs to one store, so country totals are sums of store rows.
- Sales exclude returns; return amounts and units are positive. EUR amounts are the sum of the per-line EUR amounts (already rounded), not a re-conversion.
- `FAMILY` and `MODEL_NAME` in `AGG_MODEL_COUNTRY_DAY` and `REGION` in `V_STORE_CURRENT` are the **current** values (latest version), as the API contract says.
- `COUNTRY_CODE` of a store never changes; take it from the store dimension.
- Freshness is the newest `PIPELINE_RUNS` row with `STATUS = 'SUCCESS'`: `last_business_date` = `LAST_BUSINESS_DATE`, `loaded_at` = `FINISHED_AT`. The read adapter queries it with `ORDER BY FINISHED_AT DESC LIMIT 1`; it is the cheap marker the API polls.
- `STARTED_AT` and `FINISHED_AT` are `TIMESTAMP_NTZ` holding **UTC**. Writers store UTC; readers attach UTC to the naive value.
- The read adapter loads whole tables (they are small: stores x days, models x countries x days); it never filters per request.
