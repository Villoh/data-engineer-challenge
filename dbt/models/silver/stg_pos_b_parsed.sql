{{ config(materialized='view') }}

-- One row per bronze pos-b row. Numbers are read by value and the GROSS/NET swap of TPV v4.2 is
-- undone per row, so it does not matter on which day the export changed.
with typed as (

    select
        source_file,
        export_date,
        row_no,
        _loaded_at as loaded_at,
        ticket_id,
        try_to_number(line_no) as line_no,
        store_code,
        try_to_timestamp_ntz(local_datetime) as local_datetime,
        sku,
        try_to_number(qty) as qty,
        {{ to_amount('gross_amount') }} as gross_amount,
        {{ to_amount('net_amount') }} as net_column,
        {{ to_amount('tax_amount') }} as tax_amount,
        currency
    from {{ source('bronze', 'pos_b_lines') }}

),

fixed as (

    select
        *,
        -- Before v4.2 gross = net + tax. When the columns hold gross + tax = net, they are swapped.
        coalesce(gross_amount + tax_amount = net_column, false) as amounts_swapped
    from typed

),

validated as (

    select
        *,
        iff(amounts_swapped, gross_amount, net_column) as net_amount,
        coalesce(
            ticket_id is not null and line_no is not null and store_code is not null
            and local_datetime is not null and sku is not null and qty is not null
            and currency is not null and gross_amount is not null and net_column is not null
            and tax_amount is not null,
            false
        ) as is_valid
    from fixed

)

select
    source_file,
    export_date,
    row_no,
    loaded_at,
    ticket_id,
    line_no,
    store_code,
    local_datetime,
    sku,
    qty,
    net_amount,
    amounts_swapped,
    currency,
    is_valid,
    -- Latest export wins; a valid row is never shadowed by an invalid duplicate.
    row_number() over (
        partition by ticket_id, coalesce(line_no::string, source_file || ':' || row_no)
        order by is_valid desc, export_date desc, source_file desc, row_no desc
    ) = 1 as is_latest
from validated
