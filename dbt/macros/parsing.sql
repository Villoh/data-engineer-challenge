{# Numbers are parsed by value: 12,99 and 12.99 both work, whatever the store or the day. #}
{% macro to_amount(expr) -%}
    try_to_decimal(replace(trim({{ expr }}), ',', '.'), 18, 4)
{%- endmacro %}

{# ISO 8601 text with any offset -> wall clock in UTC (TIMESTAMP_NTZ). #}
{% macro to_utc(expr) -%}
    convert_timezone('UTC', try_to_timestamp_tz({{ expr }}))::timestamp_ntz
{%- endmacro %}
