-- Lines that count: latest version, quantity <> 0, positive values, business date in the store's timezone.
-- The timezone comes from any snapshot of the store (it never changes), so early sales are kept.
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
    iff(parsed.ticket_type = 'RETURN', 'RETURN', 'SALE') as line_type,
    parsed.store_code,
    parsed.sku,
    abs(parsed.qty) as quantity,
    abs(parsed.net_amount) as net_amount_local,
    parsed.currency,
    parsed.channel,
    parsed.event_ts_utc,
    convert_timezone('UTC', store_timezones.timezone, parsed.event_ts_utc)::date as business_date,
    'pos-a' as source_system
from {{ ref('stg_pos_a_parsed') }} as parsed
inner join store_timezones on store_timezones.store_code = parsed.store_code
where parsed.is_valid
    and parsed.is_latest
    and parsed.qty <> 0
