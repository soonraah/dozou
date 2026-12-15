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
        (day_item -> 'items')::json[] as projects
    from items
),

-- Before the projects are unnested: one that left the day must not keep an old row as its latest.
marked as (
    select
        *,
        snapshot_date = max(snapshot_date) over (partition by completed_date) as is_latest_snapshot
    from parsed
),

by_project as (
    select
        snapshot_date,
        completed_date,
        is_latest_snapshot,
        unnest(projects) as project
    from marked
)

select
    snapshot_date,
    completed_date,
    is_latest_snapshot,
    project ->> 'id' as project_id,
    (project ->> 'completed')::bigint as num_completed_tasks
from by_project
