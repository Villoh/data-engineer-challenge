-- The serving objects must match docs/referencia/gold.md and contracts/contract.json exactly: name, position and,
-- where the contract gives one, type. V_SALES_LINES has no types in the contract, only names and order.
with expected (object_name, column_name, ordinal_position, data_type, numeric_precision, numeric_scale) as (

    select * from values
        ('AGG_STORE_DAY', 'STORE_CODE', 1, 'TEXT', null, null),
        ('AGG_STORE_DAY', 'BUSINESS_DATE', 2, 'DATE', null, null),
        ('AGG_STORE_DAY', 'TICKETS', 3, 'NUMBER', 18, 0),
        ('AGG_STORE_DAY', 'SALES_UNITS', 4, 'NUMBER', 18, 0),
        ('AGG_STORE_DAY', 'SALES_NET_LOCAL', 5, 'NUMBER', 18, 2),
        ('AGG_STORE_DAY', 'SALES_NET_EUR', 6, 'NUMBER', 18, 2),
        ('AGG_STORE_DAY', 'RETURNS_UNITS', 7, 'NUMBER', 18, 0),
        ('AGG_STORE_DAY', 'RETURNS_NET_LOCAL', 8, 'NUMBER', 18, 2),
        ('AGG_STORE_DAY', 'RETURNS_NET_EUR', 9, 'NUMBER', 18, 2),
        ('AGG_MODEL_COUNTRY_DAY', 'COUNTRY_CODE', 1, 'TEXT', null, null),
        ('AGG_MODEL_COUNTRY_DAY', 'MODEL_CODE', 2, 'TEXT', null, null),
        ('AGG_MODEL_COUNTRY_DAY', 'MODEL_NAME', 3, 'TEXT', null, null),
        ('AGG_MODEL_COUNTRY_DAY', 'FAMILY', 4, 'TEXT', null, null),
        ('AGG_MODEL_COUNTRY_DAY', 'BUSINESS_DATE', 5, 'DATE', null, null),
        ('AGG_MODEL_COUNTRY_DAY', 'UNITS', 6, 'NUMBER', 18, 0),
        ('AGG_MODEL_COUNTRY_DAY', 'SALES_NET_EUR', 7, 'NUMBER', 18, 2),
        ('V_STORE_CURRENT', 'STORE_CODE', 1, 'TEXT', null, null),
        ('V_STORE_CURRENT', 'COUNTRY_CODE', 2, 'TEXT', null, null),
        ('V_STORE_CURRENT', 'CURRENCY', 3, 'TEXT', null, null),
        ('V_STORE_CURRENT', 'REGION', 4, 'TEXT', null, null),
        ('V_SALES_LINES', 'TICKET_ID', 1, null, null, null),
        ('V_SALES_LINES', 'LINE_NO', 2, null, null, null),
        ('V_SALES_LINES', 'LINE_TYPE', 3, null, null, null),
        ('V_SALES_LINES', 'BUSINESS_DATE', 4, null, null, null),
        ('V_SALES_LINES', 'STORE_CODE', 5, null, null, null),
        ('V_SALES_LINES', 'REGION', 6, null, null, null),
        ('V_SALES_LINES', 'SKU', 7, null, null, null),
        ('V_SALES_LINES', 'FAMILY', 8, null, null, null),
        ('V_SALES_LINES', 'LIST_PRICE_EUR', 9, null, null, null),
        ('V_SALES_LINES', 'CHANNEL', 10, null, null, null),
        ('V_SALES_LINES', 'QUANTITY', 11, null, null, null),
        ('V_SALES_LINES', 'NET_AMOUNT_LOCAL', 12, null, null, null),
        ('V_SALES_LINES', 'CURRENCY', 13, null, null, null),
        ('V_SALES_LINES', 'NET_AMOUNT_EUR', 14, null, null, null)

),

actual as (

    select
        table_name as object_name,
        column_name,
        ordinal_position,
        data_type,
        numeric_precision,
        numeric_scale
    from {{ target.database }}.information_schema.columns
    where table_schema = '{{ ref('agg_store_day').schema }}'
        and table_name in ('AGG_STORE_DAY', 'AGG_MODEL_COUNTRY_DAY', 'V_STORE_CURRENT', 'V_SALES_LINES')

)

select
    coalesce(expected.object_name, actual.object_name) as object_name,
    coalesce(expected.column_name, actual.column_name) as column_name
from expected
full outer join actual
    on actual.object_name = expected.object_name and actual.column_name = expected.column_name
where expected.column_name is null
    or actual.column_name is null
    or actual.ordinal_position <> expected.ordinal_position
    or (expected.data_type is not null and actual.data_type <> expected.data_type)
    or (expected.numeric_precision is not null and actual.numeric_precision <> expected.numeric_precision)
    or (expected.numeric_scale is not null and actual.numeric_scale <> expected.numeric_scale)
