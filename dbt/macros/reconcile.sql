{# Gold against the source's control totals. Empty result = they agree. Used by the test
   assert_gold_matches_control_totals; run it by hand with: dbt show --select control_totals_diff #}
{% macro control_totals_diff() -%}
with gold as (

    select * from {{ ref('agg_store_day') }}

),

control as (

    select * from {{ source('bronze', 'control_totals') }}

)

select
    coalesce(control.store_code, gold.store_code) as store_code,
    coalesce(control.business_date, gold.business_date) as business_date,
    control.tickets as control_tickets, gold.tickets as gold_tickets,
    control.sales_units as control_sales_units, gold.sales_units as gold_sales_units,
    control.sales_net as control_sales_net, gold.sales_net_local as gold_sales_net_local,
    control.returns_units as control_returns_units, gold.returns_units as gold_returns_units,
    control.returns_net as control_returns_net, gold.returns_net_local as gold_returns_net_local
from control
full outer join gold
    on gold.store_code = control.store_code and gold.business_date = control.business_date
where coalesce(gold.tickets, 0) <> coalesce(control.tickets, 0)
    or coalesce(gold.sales_units, 0) <> coalesce(control.sales_units, 0)
    or coalesce(gold.sales_net_local, 0) <> coalesce(control.sales_net, 0)
    or coalesce(gold.returns_units, 0) <> coalesce(control.returns_units, 0)
    or coalesce(gold.returns_net_local, 0) <> coalesce(control.returns_net, 0)
{%- endmacro %}
