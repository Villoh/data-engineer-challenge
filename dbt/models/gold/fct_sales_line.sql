{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='line_key',
    on_schema_change='append_new_columns',
    post_hook="delete from {{ this }} where _deleted"
) }}

-- One row per sale or return line, enriched with the dimensions in force at the sale.
-- No sale is dropped for a missing dimension row: the version is the latest one that starts at or
-- before the sale, or the first one when the sale predates all of them (late-arriving dimension).
-- After a delete or the last closed version, the last known version applies.
-- Only a SKU with no history at all, or a currency with no rate on or before the day, is excluded.
--
-- Incremental (docs/incrementalidad.md): a line is recomputed when what it was built from differs from what
-- it would be built from now: its silver row (_line_hash), the versions of its store (_store_hash) or SKU
-- (_product_hash), or the rate it was converted with (_units_per_eur). Lines that are not in the table yet,
-- or that left silver, are always in play. A key that ends with no row comes back as a `_deleted` row.
with silver_lines as (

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

lines as (

    select
        *,
        hash(
            line_type, store_code, sku, quantity, net_amount_local, currency, channel,
            event_ts_utc, business_date, source_system
        ) as line_hash
    from silver_lines

),

store_hashes as (

    select store_code, hash_agg(*) as store_hash from {{ ref('dim_store') }} group by store_code

),

product_hashes as (

    select sku, hash_agg(*) as product_hash from {{ ref('dim_product') }} group by sku

),

{% if is_incremental() %}
affected as (

    select lines.ticket_id, lines.line_no
    from lines
    left join {{ this }} as stored on stored.ticket_id = lines.ticket_id and stored.line_no = lines.line_no
    left join store_hashes on store_hashes.store_code = lines.store_code
    left join product_hashes on product_hashes.sku = lines.sku
    left join {{ ref('fct_fx_rate') }} as fx
        on fx.currency = lines.currency and fx.rate_date = lines.business_date
    where stored.ticket_id is null
        or stored._line_hash is distinct from lines.line_hash
        or stored._store_hash is distinct from store_hashes.store_hash
        or stored._product_hash is distinct from product_hashes.product_hash
        or stored._units_per_eur is distinct from fx.units_per_eur
    union
    select stored.ticket_id, stored.line_no
    from {{ this }} as stored
    left join lines on lines.ticket_id = stored.ticket_id and lines.line_no = stored.line_no
    where lines.ticket_id is null

),

scoped as (

    select lines.*
    from lines
    inner join affected on affected.ticket_id = lines.ticket_id and affected.line_no = lines.line_no

),
{% else %}
scoped as (

    select * from lines

),
{% endif %}

with_store as (

    select scoped.*, store.region, store.country_code
    from scoped
    inner join {{ ref('dim_store') }} as store on store.store_code = scoped.store_code
    qualify row_number() over (
        partition by scoped.ticket_id, scoped.line_no
        order by
            iff(store.valid_from <= scoped.business_date, 0, 1),
            abs(datediff('day', store.valid_from, scoped.business_date))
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

),

enriched as (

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
        with_product.source_system,
        with_product.line_hash as _line_hash,
        store_hashes.store_hash as _store_hash,
        product_hashes.product_hash as _product_hash,
        fx.units_per_eur as _units_per_eur,
        false as _deleted
    from with_product
    inner join {{ ref('fct_fx_rate') }} as fx
        on fx.currency = with_product.currency and fx.rate_date = with_product.business_date
    left join store_hashes on store_hashes.store_code = with_product.store_code
    left join product_hashes on product_hashes.sku = with_product.sku

)

select * from enriched
{% if is_incremental() %}
union all
select
    affected.ticket_id || '-' || affected.line_no,
    affected.ticket_id, affected.line_no,
    null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null,
    true
from affected
left join enriched on enriched.ticket_id = affected.ticket_id and enriched.line_no = affected.line_no
where enriched.ticket_id is null
{% endif %}
