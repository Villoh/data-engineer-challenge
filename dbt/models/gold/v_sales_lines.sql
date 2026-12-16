{{ config(materialized='view') }}

-- The view the evaluation reads: names and order are contracts/contract.json. Extra columns are allowed,
-- but the columns of the contract must never be renamed or removed.
select
    ticket_id,
    line_no,
    line_type,
    business_date,
    store_code,
    region,
    sku,
    family,
    list_price_eur,
    channel,
    quantity,
    net_amount_local,
    currency,
    net_amount_eur
from {{ ref('fct_sales_line') }}
