with latest as (
    select
        snapshot_date,
        cash_and_deposits_jpy,
        stocks_jpy,
        investment_trusts_jpy,
        bonds_jpy,
        crypto_jpy,
        pension_jpy,
        points_jpy
    from {{ ref('money_forward__asset_snapshots') }}
    where is_latest_in_month
),

unpivoted as (
    unpivot latest
    on columns(* exclude (snapshot_date))
    into name asset_column value amount_jpy
),

by_asset_type as (
    select
        *,
        date_trunc('month', snapshot_date)::date as snapshot_month,
        replace(asset_column, '_jpy', '') as asset_type
    from unpivoted
)

select
    snapshot_month,
    asset_type,
    snapshot_date,
    amount_jpy
from by_asset_type
