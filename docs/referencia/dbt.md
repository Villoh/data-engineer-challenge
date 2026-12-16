# dbt: silver and gold

Project in `dbt/` (profile `retail`, key-pair auth from the `SNOWFLAKE_*` environment, schema prefix from `SNOWFLAKE_SCHEMA_PREFIX`). Bronze is a dbt source (`models/sources.yml`), created by `sql/bronze/*.sql`; `GOLD.PIPELINE_RUNS` by `sql/gold/*.sql`. Contracts: `docs/referencia/bronze.md`, `docs/referencia/gold.md`, `contracts/contract.json`.

Run from `dbt/` (it holds `profiles.yml`) or pass `--project-dir dbt --profiles-dir dbt`.

## Run order

| Step | Command | Notes |
|---|---|---|
| Runtime (`deploy`, `run-day`) | `dbt run` | Builds everything, also on empty bronze: `V_SALES_LINES` and the serving objects exist with zero rows. No tests at runtime |
| First time, or CI | `dbt run --empty` | Creates the models with no rows so unit tests can read column types |
| Unit tests | `dbt test --select test_type:unit` | Rules with mocked inputs, no real data needed |
| Data tests | `dbt test --select test_type:data` | Keys, accepted values, relationships, accounting, contract and reconciliation |
| Reconciliation by hand | `dbt show --select control_totals_diff` | Empty = gold agrees with `CONTROL_TOTALS`. Also `dbt test --select assert_gold_matches_control_totals --store-failures` |
| Offline (no Snowflake) | `uv run pytest dbt/project_tests` | DDL against bronze.md, `dbt parse`, schema prefix, serving columns |

## Models

| Layer | Model | Kind | What it is |
|---|---|---|---|
| silver | `stg_pos_a_parsed` | view | One row per line of every pos-a message that is a ticket. Flags `is_valid`, `is_latest` |
| silver | `stg_pos_a_lines` | table | Latest version, qty <> 0, positive, business date in the store timezone |
| silver | `stg_pos_b_parsed` | view | One row per bronze row, decimals by value, GROSS/NET swap undone per row |
| silver | `stg_pos_b_lines` | table | Same shape as `stg_pos_a_lines` |
| silver | `stg_catalog_changes` | table | Catalog events typed and deduplicated |
| silver | `stg_store_snapshots` | table | Snapshots typed |
| silver | `stg_fx_rates` | table | Usable rates only (> 0) |
| silver | `stg_rejected_rows` | table | Every refused message, line or row with `source`, `ref`, `reason` (`MALFORMED_JSON`, `NOT_A_TICKET`, `MISSING_FIELD`, `INVALID_VALUE`, `UNKNOWN_STORE`, `ZERO_QUANTITY`) |
| gold | `dim_store` | table | SCD2 by row hash over daily snapshots |
| gold | `dim_product` | table | SCD2 per SKU by `(changed_at, seq)`; `D` closes the version |
| gold | `fct_fx_rate` | table | One row per currency and calendar day, as-of rate, EUR = 1 |
| gold | `fct_sales_line` | table | Grain `(ticket_id, line_no)`, pos-a + pos-b, enriched |
| gold | `v_sales_lines` | view | `GOLD.V_SALES_LINES`, exactly the contract columns |
| gold | `agg_store_day` | table | Serving, `docs/referencia/gold.md` |
| gold | `agg_model_country_day` | table | Serving, `docs/referencia/gold.md` |
| gold | `v_store_current` | view | Serving, `docs/referencia/gold.md` |

Rules worth knowing:
- **Late-arriving dimensions.** A sale is never dropped for a missing dimension row. The version applied is the latest one starting at or before the sale (instant for products, date for stores), or the first one if the sale predates them all. Only a SKU with no history at all, or a currency with no rate on or before the day, is excluded; `assert_no_line_lost_in_fct_sales_line` fails on any other loss.
- **Nothing disappears silently in silver.** `assert_pos_a_messages_accounted` and `assert_pos_b_rows_accounted` check every bronze row is parsed or rejected.
- **EUR** = `ROUND(net_local / rate, 2)` once per line, rate of the business date.
- `dbt_utils` is not used (no package download at deploy): `unique_combination` is a local generic test.

## Checked offline on the dev dataset (not on Snowflake)

The silver and `agg_store_day` rules were re-implemented in Python on the development data and compared with `/v1/control-totals`: 1608 store-days, no difference in units, local net amounts and returns. `tickets` = distinct tickets with at least one SALE line. The unknown store `XX-TST-999` appears in pos-a, in no snapshot and no control total: it is rejected as `UNKNOWN_STORE`. EUR amounts could not be checked this way (control totals are local).

## Verified on Snowflake (empty bronze) and what is still open

Run on `DE_TEST`: `sql/` DDL, `dbt run` (16/16 models, also on empty bronze), the 35 unit tests and the 130 data tests all pass. The unit tests exercise the real Snowflake functions on fixtures: JSON string and float amounts, `convert_timezone`, `last_value ... ignore nulls` (it needs an explicit frame, see `fct_fx_rate`), the half-up rounding of `x.xx5`, `QUALIFY` fallbacks. `assert_gold_serving_contract` is the one data test that is not vacuous on empty data: it compares the real column names, order and NUMBER types of the serving objects.

Still open, because bronze was empty:
- **Row-based data tests are vacuous**: `not_null`, `unique_combination`, `accepted_values`, `relationships`, `assert_pos_a_messages_accounted`, `assert_pos_b_rows_accounted`, `assert_no_line_lost_in_fct_sales_line` and `assert_gold_matches_control_totals` pass trivially. They mean something only after a backfill.
- **Real-data shapes** not covered by fixtures: `try_to_number('1.0')` for a quantity, `try_to_timestamp_tz` on every exported_at format, timestamps of pos-b with fractions.
- **pos-b duplicates** have no version: the latest export wins, then the later row. If duplicates differ in value, that choice matters.
- **Store timezone** is taken from the latest snapshot and assumed constant; store attributes absent from later snapshots keep their last version as current.
- **EUR amounts** have no independent reference (control totals are local).
- `PIPELINE_RUNS` created earlier with `TIMESTAMP_TZ` is not altered by `CREATE TABLE IF NOT EXISTS`; drop it once.
