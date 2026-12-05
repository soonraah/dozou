select
    date as snapshot_date,
    total_yen as total_jpy,
    cash_and_deposits_yen as cash_and_deposits_jpy,
    stocks_yen as stocks_jpy,
    investment_trusts_yen as investment_trusts_jpy,
    bonds_yen as bonds_jpy,
    crypto_yen as crypto_jpy,
    pension_yen as pension_jpy,
    points_yen as points_jpy,
    date = max(date) over (partition by date_trunc('month', date)) as is_latest_in_month
from {{ source('money_forward', 'asset_snapshots') }}
