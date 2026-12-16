-- docs/referencia/gold.md. Name and family are the current ones: the latest version over all SKUs of the model.
with current_model as (

    select
        model_code,
        max_by(model_name, valid_from) as model_name,
        max_by(family, valid_from) as family
    from {{ ref('dim_product') }}
    group by model_code

)

select
    fct.country_code,
    fct.model_code,
    current_model.model_name,
    current_model.family,
    fct.business_date,
    sum(iff(fct.line_type = 'SALE', fct.quantity, 0))::number(18, 0) as units,
    sum(iff(fct.line_type = 'SALE', fct.net_amount_eur, 0))::number(18, 2) as sales_net_eur
from {{ ref('fct_sales_line') }} as fct
inner join current_model on current_model.model_code = fct.model_code
group by fct.country_code, fct.model_code, current_model.model_name, current_model.family, fct.business_date
