{# Models use the layer name as schema, prefixed by SNOWFLAKE_SCHEMA_PREFIX: empty gives SILVER, GOLD. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (env_var('SNOWFLAKE_SCHEMA_PREFIX', '') ~ custom_schema_name) | upper }}
{%- endmacro %}
