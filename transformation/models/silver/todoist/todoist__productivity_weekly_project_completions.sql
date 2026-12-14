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
        (week_item -> 'items')::json[] as projects
    from items
),

-- Before the projects are unnested: one that left the week must not keep an old row as its latest.
marked as (
    select
        *,
        snapshot_date = max(snapshot_date) over (partition by week_start_date) as is_latest_snapshot
    from parsed
),

by_project as (
    select
        snapshot_date,
        week_start_date,
        week_end_date,
        is_latest_snapshot,
        unnest(projects) as project
    from marked
)

select
    snapshot_date,
    week_start_date,
    week_end_date,
    is_latest_snapshot,
    project ->> 'id' as project_id,
    (project ->> 'completed')::bigint as num_completed_tasks
from by_project
