select
    id as transaction_id,
    date as transaction_date,
    description,
    amount_yen as amount_jpy,
    financial_institution,
    major_category,
    minor_category,
    memo,
    is_transfer,
    is_calculation_target
from {{ source('money_forward', 'transactions') }}
