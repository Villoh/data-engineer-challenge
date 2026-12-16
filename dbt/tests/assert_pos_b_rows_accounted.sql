-- Every bronze pos-b row reaches stg_pos_b_parsed (valid or flagged invalid). None vanishes.
select bronze.source_file, bronze.row_no
from {{ source('bronze', 'pos_b_lines') }} as bronze
left join {{ ref('stg_pos_b_parsed') }} as parsed
    on parsed.source_file = bronze.source_file and parsed.row_no = bronze.row_no
where parsed.row_no is null
