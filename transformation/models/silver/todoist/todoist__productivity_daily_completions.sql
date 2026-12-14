with items as (
    select
        snapshot_date,
        unnest(days_items::json[]) as day_item
    from {{ source('todoist', 'productivity_stats') }}
),

parsed as (
    select
        snapshot_date,
        (day_item ->> 'date')::date as completed_date,
        (day_item ->> 'total_completed')::bigint as num_completed_tasks
    from items
)

select
    *,
    snapshot_date = max(snapshot_date) over (partition by completed_date) as is_latest_snapshot
from parsed
