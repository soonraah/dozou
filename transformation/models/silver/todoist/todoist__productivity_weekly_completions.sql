with items as (
    select
        snapshot_date,
        unnest(week_items::json[]) as week_item
    from {{ source('todoist', 'productivity_stats') }}
),

parsed as (
    select
        snapshot_date,
        (week_item ->> 'from')::date as week_start_date,
        (week_item ->> 'to')::date as week_end_date,
        (week_item ->> 'total_completed')::bigint as num_completed_tasks
    from items
)

select
    *,
    snapshot_date = max(snapshot_date) over (partition by week_start_date) as is_latest_snapshot
from parsed
