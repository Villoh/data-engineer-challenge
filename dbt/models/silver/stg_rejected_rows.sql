-- Everything silver refuses, one row per rejected message, line or file row (ref as in docs/referencia/bronze.md).
-- Superseded versions and duplicates are not rejections: the latest one is kept.
with pos_a_messages as (

    select
        kafka_topic || ':' || kafka_partition || ':' || kafka_offset as ref,
        try_parse_json(raw_value) as ticket
    from {{ source('bronze', 'pos_a_messages') }}

),

catalog_messages as (

    select
        kafka_topic || ':' || kafka_partition || ':' || kafka_offset as ref,
        try_parse_json(raw_value) as payload
    from {{ source('bronze', 'catalog_messages') }}

),

known_stores as (

    select distinct store_code from {{ ref('stg_store_snapshots') }}

)

select
    'pos-a.tickets' as source,
    ref,
    case
        when ticket is null then 'MALFORMED_JSON'
        when ticket:ticket_id::string is null then 'NOT_A_TICKET'
        else 'MISSING_FIELD'
    end as reason,
    'message' as detail
from pos_a_messages
where ticket is null
    or ticket:ticket_id::string is null
    or coalesce(array_size(ticket:lines), 0) = 0

union all

select
    'catalog.products' as source,
    ref,
    'MALFORMED_JSON' as reason,
    'message' as detail
from catalog_messages
where payload is null

union all

select
    'pos-a.tickets' as source,
    kafka_topic || ':' || kafka_partition || ':' || kafka_offset || '#' || line_idx as ref,
    case
        when not is_valid then 'INVALID_VALUE'
        when qty = 0 then 'ZERO_QUANTITY'
        else 'UNKNOWN_STORE'
    end as reason,
    'ticket ' || ticket_id as detail
from {{ ref('stg_pos_a_parsed') }}
where is_latest
    and (not is_valid or qty = 0 or store_code not in (select store_code from known_stores))

union all

select
    'pos-b' as source,
    source_file || ':' || row_no as ref,
    case
        when not is_valid then 'INVALID_VALUE'
        when qty = 0 then 'ZERO_QUANTITY'
        else 'UNKNOWN_STORE'
    end as reason,
    'ticket ' || coalesce(ticket_id, '?') as detail
from {{ ref('stg_pos_b_parsed') }}
where is_latest
    and (not is_valid or qty = 0 or store_code not in (select store_code from known_stores))
