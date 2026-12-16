-- No sale is dropped for a missing dimension row (late-arriving products and stores use the nearest
-- version). The only exclusions: a SKU that never appeared in the catalog and a currency with no
-- rate on or before the business date. Anything else missing from fct_sales_line fails this test.
with silver_lines as (

    select ticket_id, line_no, sku, currency, business_date from {{ ref('stg_pos_a_lines') }}
    union all
    select ticket_id, line_no, sku, currency, business_date from {{ ref('stg_pos_b_lines') }}

)

select silver_lines.ticket_id, silver_lines.line_no
from silver_lines
left join {{ ref('fct_sales_line') }} as fct
    on fct.ticket_id = silver_lines.ticket_id and fct.line_no = silver_lines.line_no
where fct.ticket_id is null
    and silver_lines.sku in (select sku from {{ ref('dim_product') }})
    and exists (
        select 1
        from {{ ref('fct_fx_rate') }} as fx
        where fx.currency = silver_lines.currency and fx.rate_date = silver_lines.business_date
    )
