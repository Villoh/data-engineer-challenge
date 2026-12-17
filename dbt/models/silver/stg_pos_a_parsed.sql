{{ config(materialized='view') }}

-- One row per line of every message that is a ticket. Nothing is dropped here: bad values and
-- superseded versions are flags, so stg_rejected_rows can count them and the lines model can filter.
with messages as (

    select
        kafka_topic,
        kafka_partition,
        kafka_offset,
        _loaded_at as loaded_at,
        try_parse_json(raw_value) as ticket
    from {{ source('bronze', 'pos_a_messages') }}

),

flattened as (

    -- Truncated JSON, heartbeats and tickets without lines flatten to nothing.
    select
        messages.kafka_topic,
        messages.kafka_partition,
        messages.kafka_offset,
        messages.loaded_at,
        messages.ticket,
        line.index as line_idx,
        line.value as line
    from messages, lateral flatten(input => messages.ticket:lines) as line
    where messages.ticket:ticket_id::string is not null

),

typed as (

    select
        kafka_topic,
        kafka_partition,
        kafka_offset,
        loaded_at,
        line_idx,
        ticket:ticket_id::string as ticket_id,
        try_to_number(ticket:version::string) as version,
        {{ to_utc('ticket:exported_at::string') }} as exported_at,
        upper(ticket:ticket_type::string) as ticket_type,
        ticket:store_code::string as store_code,
        {{ to_utc('ticket:ts::string') }} as event_ts_utc,
        ticket:currency::string as currency,
        coalesce(upper(ticket:channel::string), 'STORE') as channel,
        try_to_number(line:line_no::string) as line_no,
        line:sku::string as sku,
        try_to_number(line:qty::string) as qty,
        {{ to_amount('line:net_amount::string') }} as net_amount
    from flattened

),

validated as (

    select
        *,
        coalesce(
            version is not null and exported_at is not null and store_code is not null
            and event_ts_utc is not null and currency is not null and line_no is not null
            and sku is not null and qty is not null and net_amount is not null,
            false
        ) as is_valid
    from typed

)

select
    *,
    -- A valid row always beats an invalid one; a line without number is its own group.
    row_number() over (
        partition by ticket_id, coalesce(line_no::string, '#' || line_idx)
        order by is_valid desc, version desc, exported_at desc, kafka_partition desc, kafka_offset desc
    ) = 1 as is_latest
from validated
