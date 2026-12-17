{# Shared by the incremental silver models (docs/incrementalidad.md). #}

{# Bronze load time already processed, minus the lookback. An empty table processes everything. #}
{% macro incremental_cutoff() -%}
    select coalesce(
        (select dateadd(hour, -{{ var('incremental_lookback_hours') }}, max(_loaded_at)) from {{ this }}),
        '1900-01-01'::timestamp_ntz
    ) as value
{%- endmacro %}

{# Stores whose lines must be recomputed whatever their messages say: the store has just become known
   (its lines were excluded until now, and their messages are old) or its timezone changed. Needs the
   store_timezones CTE of the model. Written with joins: Snowflake does not accept these subqueries in an OR. #}
{% macro touched_stores() -%}
    select store_timezones.store_code
    from store_timezones
    left join (
        select store_code, min(_timezone) as first_timezone, max(_timezone) as last_timezone
        from {{ this }}
        group by store_code
    ) as stored on stored.store_code = store_timezones.store_code
    where stored.store_code is null
        or stored.first_timezone is distinct from store_timezones.timezone
        or stored.last_timezone is distinct from store_timezones.timezone
{%- endmacro %}
