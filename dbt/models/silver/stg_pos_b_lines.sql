{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['ticket_id', 'line_no'],
    on_schema_change='append_new_columns',
    post_hook="delete from {{ this }} where _deleted"
) }}

-- Lines that count: latest row, quantity <> 0, positive values. pos-b already gives local time.
-- Incremental exactly as stg_pos_a_lines (docs/incrementalidad.md): the affected keys are recomputed from all
-- their rows; a key that ends with no line comes back as a `_deleted` row.
with store_timezones as (

    select
        store_code,
        max_by(timezone, snapshot_date) as timezone
    from {{ ref('stg_store_snapshots') }}
    group by store_code

),

{% if is_incremental() %}
cutoff as (

    {{ incremental_cutoff() }}

),

touched_stores as (

    {{ touched_stores() }}

),

affected as (

    select ticket_id, line_no
    from {{ ref('stg_pos_b_parsed') }}
    cross join cutoff
    where ticket_id is not null and line_no is not null and loaded_at >= cutoff.value
    union
    select parsed.ticket_id, parsed.line_no
    from {{ ref('stg_pos_b_parsed') }} as parsed
    inner join touched_stores on touched_stores.store_code = parsed.store_code
    where parsed.ticket_id is not null and parsed.line_no is not null

),
{% endif %}

scoped as (

    select
        *,
        max(loaded_at) over (partition by ticket_id, line_no) as key_loaded_at
    from {{ ref('stg_pos_b_parsed') }}
    {% if is_incremental() %}
    where (ticket_id, line_no) in (select ticket_id, line_no from affected)
    {% endif %}

),

lines as (

    select
        scoped.ticket_id,
        scoped.line_no,
        iff(scoped.qty < 0, 'RETURN', 'SALE') as line_type,
        scoped.store_code,
        scoped.sku,
        abs(scoped.qty) as quantity,
        abs(scoped.net_amount) as net_amount_local,
        scoped.currency,
        'STORE' as channel,
        convert_timezone(store_timezones.timezone, 'UTC', scoped.local_datetime) as event_ts_utc,
        scoped.local_datetime::date as business_date,
        'pos-b' as source_system,
        scoped.key_loaded_at as _loaded_at,
        store_timezones.timezone as _timezone,
        false as _deleted
    from scoped
    inner join store_timezones on store_timezones.store_code = scoped.store_code
    where scoped.is_valid
        and scoped.is_latest
        and scoped.qty <> 0

)

select * from lines
{% if is_incremental() %}
union all
select
    affected.ticket_id, affected.line_no,
    null, null, null, null, null, null, null, null, null, null, null, null, true
from affected
left join lines on lines.ticket_id = affected.ticket_id and lines.line_no = affected.line_no
where lines.ticket_id is null
{% endif %}
