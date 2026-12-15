with items as (
    select
        snapshot_date,
        unnest(karma_graph_data::json[]) as day_item
    from {{ source('todoist', 'productivity_stats') }}
),

parsed as (
    select
        snapshot_date,
        (day_item ->> 'date')::date as karma_date,
        (day_item ->> 'karma_avg')::bigint as avg_karma
    from items
)

select
    *,
    snapshot_date = max(snapshot_date) over (partition by karma_date) as is_latest_snapshot
from parsed
