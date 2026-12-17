{# Shared by the incremental silver models (docs/incrementalidad.md). #}

{# Bronze load time already processed, minus the lookback. An empty table processes everything. #}
{% macro incremental_cutoff() -%}
    coalesce(
        (select dateadd(hour, -{{ var('incremental_lookback_hours') }}, max(_loaded_at)) from {{ this }}),
        '1900-01-01'::timestamp_ntz
    )
{%- endmacro %}

{# Stores whose lines must be recomputed whatever their messages say: the store has just become known
   (its lines were excluded until now, and their messages are old) or its timezone changed. #}
{% macro touched_stores() -%}
    select store_timezones.store_code
    from store_timezones
    where not exists (select 1 from {{ this }} as lines where lines.store_code = store_timezones.store_code)
        or exists (
            select 1 from {{ this }} as lines
            where lines.store_code = store_timezones.store_code
                and lines._timezone is distinct from store_timezones.timezone
        )
{%- endmacro %}
