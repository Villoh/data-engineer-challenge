-- A zero or negative rate would break the EUR conversion, so it is not a usable rate.
select
    rate_date,
    upper(trim(currency)) as currency,
    units_per_eur
from {{ source('bronze', 'fx_rates') }}
where rate_date is not null and units_per_eur > 0
