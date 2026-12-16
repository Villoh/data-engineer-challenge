-- One row per sale or return line, enriched with the dimensions in force at the sale.
-- No sale is dropped for a missing dimension row: the version is the latest one that starts at or
-- before the sale, or the first one when the sale predates all of them (late-arriving dimension).
-- After a delete or the last closed version, the last known version applies.
-- Only a SKU with no history at all, or a currency with no rate on or before the day, is excluded.
with lines as (

    select
        ticket_id, line_no, line_type, store_code, sku, quantity, net_amount_local,
        currency, channel, event_ts_utc, business_date, source_system
    from {{ ref('stg_pos_a_lines') }}
    union all
    select
        ticket_id, line_no, line_type, store_code, sku, quantity, net_amount_local,
        currency, channel, event_ts_utc, business_date, source_system
    from {{ ref('stg_pos_b_lines') }}

),

with_store as (

    select lines.*, store.region, store.country_code
    from lines
    inner join {{ ref('dim_store') }} as store on store.store_code = lines.store_code
    qualify row_number() over (
        partition by lines.ticket_id, lines.line_no
        order by
            iff(store.valid_from <= lines.business_date, 0, 1),
            abs(datediff('day', store.valid_from, lines.business_date))
    ) = 1

),

with_product as (

    select with_store.*, product.model_code, product.family, product.list_price_eur
    from with_store
    inner join {{ ref('dim_product') }} as product on product.sku = with_store.sku
    qualify row_number() over (
        partition by with_store.ticket_id, with_store.line_no
        order by
            iff(product.valid_from <= with_store.event_ts_utc, 0, 1),
            abs(datediff('second', product.valid_from, with_store.event_ts_utc))
    ) = 1

)

select
    with_product.ticket_id || '-' || with_product.line_no as line_key,
    with_product.ticket_id,
    with_product.line_no,
    with_product.line_type,
    with_product.business_date,
    with_product.store_code,
    with_product.region,
    with_product.country_code,
    with_product.sku,
    with_product.model_code,
    with_product.family,
    with_product.list_price_eur::number(18, 2) as list_price_eur,
    with_product.channel,
    with_product.quantity,
    round(with_product.net_amount_local, 2)::number(18, 2) as net_amount_local,
    with_product.currency,
    -- Rounded once per line, half up, as the Python domain does.
    round(with_product.net_amount_local / fx.units_per_eur, 2)::number(18, 2) as net_amount_eur,
    with_product.event_ts_utc,
    with_product.source_system
from with_product
inner join {{ ref('fct_fx_rate') }} as fx
    on fx.currency = with_product.currency and fx.rate_date = with_product.business_date
