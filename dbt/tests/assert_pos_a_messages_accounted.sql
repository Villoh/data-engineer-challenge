-- Every pos-a message is either parsed into lines or rejected at message level. None vanishes.
with messages as (
    select kafka_topic || ':' || kafka_partition || ':' || kafka_offset as ref
    from {{ source('bronze', 'pos_a_messages') }}
),

parsed as (
    select distinct kafka_topic || ':' || kafka_partition || ':' || kafka_offset as ref
    from {{ ref('stg_pos_a_parsed') }}
),

rejected as (
    select ref
    from {{ ref('stg_rejected_rows') }}
    where source = 'pos-a.tickets'
      and reason in ('MALFORMED_JSON', 'NOT_A_TICKET', 'MISSING_FIELD')
)

select messages.ref
from messages
left join parsed on parsed.ref = messages.ref
left join rejected on rejected.ref = messages.ref
where parsed.ref is null
  and rejected.ref is null
