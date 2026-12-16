-- One row per currency and calendar day with the last rate published on or before that day.
-- The calendar runs from the first known day to the last, so weekends after the last published rate
-- are covered. Before a currency's first rate there is no row. EUR is 1.
with known_days as (

    select rate_date as day from {{ ref('stg_fx_rates') }}
    union all
    select business_date from {{ ref('stg_pos_a_lines') }}
    union all
    select business_date from {{ ref('stg_pos_b_lines') }}

),

bounds as (

    select min(day) as first_day, max(day) as last_day from known_days

),

calendar as (

    -- shortcut: 20000 days (~54 years) of calendar, raise the generator if a dataset ever spans more
    select dateadd(day, numbers.n, bounds.first_day) as day
    from bounds
    cross join (
        select row_number() over (order by seq4()) - 1 as n from table(generator(rowcount => 20000))
    ) as numbers
    where dateadd(day, numbers.n, bounds.first_day) <= bounds.last_day

),

currencies as (

    select 'EUR' as currency
    union
    select currency from {{ ref('stg_fx_rates') }}

),

published as (

    select
        calendar.day as rate_date,
        currencies.currency,
        rates.units_per_eur as published_rate,
        rates.rate_date as published_date
    from calendar
    cross join currencies
    left join {{ ref('stg_fx_rates') }} as rates
        on rates.rate_date = calendar.day and rates.currency = currencies.currency

),

as_of as (

    select
        rate_date,
        currency,
        iff(
            currency = 'EUR', 1,
            last_value(published_rate) ignore nulls over (
                partition by currency order by rate_date rows between unbounded preceding and current row
            )
        ) as units_per_eur,
        iff(
            currency = 'EUR', rate_date,
            last_value(published_date) ignore nulls over (
                partition by currency order by rate_date rows between unbounded preceding and current row
            )
        ) as published_on
    from published

)

select rate_date, currency, units_per_eur, published_on
from as_of
where units_per_eur is not null
