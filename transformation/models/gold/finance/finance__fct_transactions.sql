select
    transaction_id,
    transaction_date,
    date_trunc('month', transaction_date)::date as transaction_month,
    {{ category_key('major_category', 'minor_category') }} as category_key,
    description,
    amount_jpy,
    financial_institution,
    memo
from {{ ref('money_forward__transactions') }}
where not is_transfer and is_calculation_target
