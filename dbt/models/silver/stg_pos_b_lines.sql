-- Lines that count: latest row, quantity <> 0, positive values. pos-b already gives local time.
with store_timezones as (

    select
        store_code,
        max_by(timezone, snapshot_date) as timezone
    from {{ ref('stg_store_snapshots') }}
    group by store_code

)

select
    parsed.ticket_id,
    parsed.line_no,
    iff(parsed.qty < 0, 'RETURN', 'SALE') as line_type,
    parsed.store_code,
    parsed.sku,
    abs(parsed.qty) as quantity,
    abs(parsed.net_amount) as net_amount_local,
    parsed.currency,
    'STORE' as channel,
    convert_timezone(store_timezones.timezone, 'UTC', parsed.local_datetime) as event_ts_utc,
    parsed.local_datetime::date as business_date,
    'pos-b' as source_system
from {{ ref('stg_pos_b_parsed') }} as parsed
inner join store_timezones on store_timezones.store_code = parsed.store_code
where parsed.is_valid
    and parsed.is_latest
    and parsed.qty <> 0
