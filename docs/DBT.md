# dbt: silver and gold

Project in `dbt/` (profile `retail`, key-pair auth from the `SNOWFLAKE_*` environment, schema prefix from `SNOWFLAKE_SCHEMA_PREFIX`). Bronze is a dbt source (`models/sources.yml`), created by `sql/bronze/*.sql`; `GOLD.PIPELINE_RUNS` by `sql/gold/*.sql`. Contracts: `docs/BRONZE.md`, `docs/GOLD.md`, `contracts/contract.json`.

Run from `dbt/` (it holds `profiles.yml`) or pass `--project-dir dbt --profiles-dir dbt`.

## Run order

| Step | Command | Notes |
|---|---|---|
| Runtime (`deploy`, `run-day`) | `dbt run` | Builds everything, also on empty bronze: `V_SALES_LINES` and the serving objects exist with zero rows. No tests at runtime |
| First time, or CI | `dbt run --empty` | Creates the models with no rows so unit tests can read column types |
| Unit tests | `dbt test --select test_type:unit` | Rules with mocked inputs, no real data needed |
| Data tests | `dbt test --select test_type:data` | Keys, accepted values, relationships, accounting, contract and reconciliation |
| Reconciliation by hand | `dbt show --select control_totals_diff` | Empty = gold agrees with `CONTROL_TOTALS`. Also `dbt test --select assert_gold_matches_control_totals --store-failures` |
| Offline (no Snowflake) | `uv run pytest dbt/project_tests` | DDL against BRONZE.md, `dbt parse`, schema prefix, serving columns |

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
| gold | `agg_store_day` | table | Serving, `docs/GOLD.md` |
| gold | `agg_model_country_day` | table | Serving, `docs/GOLD.md` |
| gold | `v_store_current` | view | Serving, `docs/GOLD.md` |

Rules worth knowing:
- **Late-arriving dimensions.** A sale is never dropped for a missing dimension row. The version applied is the latest one starting at or before the sale (instant for products, date for stores), or the first one if the sale predates them all. Only a SKU with no history at all, or a currency with no rate on or before the day, is excluded; `assert_no_line_lost_in_fct_sales_line` fails on any other loss.
- **Nothing disappears silently in silver.** `assert_pos_a_messages_accounted` and `assert_pos_b_rows_accounted` check every bronze row is parsed or rejected.
- **EUR** = `ROUND(net_local / rate, 2)` once per line, rate of the business date.
- `dbt_utils` is not used (no package download at deploy): `unique_combination` is a local generic test.

## Checked offline on the dev dataset (not on Snowflake)

The silver and `agg_store_day` rules were re-implemented in Python on the development data and compared with `/v1/control-totals`: 1608 store-days, no difference in units, local net amounts and returns. `tickets` = distinct tickets with at least one SALE line. The unknown store `XX-TST-999` appears in pos-a, in no snapshot and no control total: it is rejected as `UNKNOWN_STORE`. EUR amounts could not be checked this way (control totals are local).

## Not confirmed on real Snowflake

Nothing in this project has run against Snowflake yet. Only `dbt parse` and the offline tests ran. First things to look at if something fails:
- **Unit tests** need the models built once (`dbt run --empty`) and read column types from them. YAML fixtures use `rows: []` for unused inputs.
- **JSON to number**: `line:net_amount::string` of a float variant, `try_to_number('1.0')` for a quantity, `try_to_timestamp_tz` on `...Z` strings (`macros/parsing.sql`).
- **`convert_timezone`** in three-argument form on `TIMESTAMP_NTZ` (silver lines): pos-a UTC to local date, pos-b local to UTC.
- **`last_value(... ignore nulls)`** and `generator(rowcount => 20000)` in `fct_fx_rate`.
- **Division scale**: `NUMBER(18,4) / NUMBER(18,8)` followed by `ROUND(., 2)`; half-up edge cases (`x.xx5`) are covered by a unit test, not by real data.
- **`information_schema.columns`** test (`assert_gold_serving_contract`): expects `TEXT`, `DATE`, `NUMBER` with precision and scale; the schema is taken from `agg_store_day`.
- **pos-b duplicates** have no version: the latest export wins, then the later row. If duplicates differ in value, that choice matters.
- **Store timezone** is taken from the latest snapshot and assumed constant; store attributes absent from later snapshots keep their last version as current.
- `PIPELINE_RUNS` created earlier with `TIMESTAMP_TZ` is not altered by `CREATE TABLE IF NOT EXISTS`; drop it once (it is empty before the first run).
