select
    snapshot_date,
    trim(store_code) as store_code,
    name,
    upper(trim(country_code)) as country_code,
    city,
    upper(trim(currency)) as currency,
    trim(timezone) as timezone,
    pos_system,
    region,
    format,
    opened_on
from {{ source('bronze', 'store_snapshots') }}
