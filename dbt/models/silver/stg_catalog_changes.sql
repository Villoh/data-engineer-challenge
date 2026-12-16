-- Catalog events typed. Order them by (changed_at, seq): seq alone is not monotonic.
with messages as (

    select
        kafka_partition,
        kafka_offset,
        try_parse_json(raw_value) as payload
    from {{ source('bronze', 'catalog_messages') }}

),

typed as (

    select
        kafka_partition,
        kafka_offset,
        try_to_number(payload:seq::string) as seq,
        upper(payload:op::string) as op,
        {{ to_utc('payload:changed_at::string') }} as changed_at,
        payload:sku::string as sku,
        payload:after:model_code::string as model_code,
        payload:after:model_name::string as model_name,
        payload:after:family::string as family,
        payload:after:section::string as section,
        payload:after:color_code::string as color_code,
        payload:after:color_name::string as color_name,
        payload:after:size::string as size,
        payload:after:season::string as season,
        {{ to_amount('payload:after:list_price_eur::string') }} as list_price_eur,
        payload:after:status::string as status
    from messages
    where payload is not null

)

select
    seq, op, changed_at, sku, model_code, model_name, family, section,
    color_code, color_name, size, season, list_price_eur, status
from typed
where seq is not null and op is not null and changed_at is not null and sku is not null
qualify row_number() over (partition by sku, seq order by kafka_partition, kafka_offset) = 1
