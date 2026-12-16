-- docs/referencia/gold.md. One row per store and day with at least one sale or return line.
-- Tickets count distinct tickets with a SALE line (confirmed against the control totals).
select
    store_code,
    business_date,
    count(distinct iff(line_type = 'SALE', ticket_id, null))::number(18, 0) as tickets,
    sum(iff(line_type = 'SALE', quantity, 0))::number(18, 0) as sales_units,
    sum(iff(line_type = 'SALE', net_amount_local, 0))::number(18, 2) as sales_net_local,
    sum(iff(line_type = 'SALE', net_amount_eur, 0))::number(18, 2) as sales_net_eur,
    sum(iff(line_type = 'RETURN', quantity, 0))::number(18, 0) as returns_units,
    sum(iff(line_type = 'RETURN', net_amount_local, 0))::number(18, 2) as returns_net_local,
    sum(iff(line_type = 'RETURN', net_amount_eur, 0))::number(18, 2) as returns_net_eur
from {{ ref('fct_sales_line') }}
group by store_code, business_date
