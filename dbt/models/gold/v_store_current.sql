{{ config(materialized='view') }}

-- docs/GOLD.md. The latest version of each store.
select store_code, country_code, currency, region
from {{ ref('dim_store') }}
where is_current
