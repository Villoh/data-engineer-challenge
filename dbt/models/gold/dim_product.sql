-- SCD2 per SKU. Events are ordered by (changed_at, seq): seq alone is not monotonic.
-- A delete (D) closes the version in force and opens none; an insert after it opens a new one.
with events as (

    select
        *,
        lead(changed_at) over (partition by sku order by changed_at, seq) as valid_to
    from {{ ref('stg_catalog_changes') }}

)

select
    sku, model_code, model_name, family, section, color_code, color_name, size, season, list_price_eur, status,
    changed_at as valid_from,
    valid_to,
    valid_to is null as is_current
from events
where op <> 'D'
    -- two events at the same instant: only the last one is a version
    and (valid_to is null or valid_to > changed_at)
