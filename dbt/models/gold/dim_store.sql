-- SCD2 by differences between daily snapshots: a new version whenever ANY attribute changes.
-- valid_from is inclusive, valid_to exclusive, null means current.
with snapshots as (

    select
        *,
        hash(name, country_code, city, currency, timezone, pos_system, region, format, opened_on) as attributes_hash
    from {{ ref('stg_store_snapshots') }}

),

changes as (

    select
        *,
        lag(attributes_hash) over (partition by store_code order by snapshot_date) as previous_hash
    from snapshots

),

versions as (

    select
        *,
        snapshot_date as valid_from,
        lead(snapshot_date) over (partition by store_code order by snapshot_date) as valid_to
    from changes
    where previous_hash is null or previous_hash <> attributes_hash

)

select
    store_code, name, country_code, city, currency, timezone, pos_system, region, format, opened_on,
    valid_from,
    valid_to,
    valid_to is null as is_current
from versions
