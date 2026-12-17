with snapshots as (
    select
        *,
        md5(task_id) as task_key,
        md5(project_id) as project_key,
        coalesce(due_date < snapshot_date, false) as is_overdue,
        'P' || (5 - priority) as priority_label
    from {{ ref('todoist__tasks') }}
)

select
    snapshot_date,
    task_key,
    project_key,
    due_date,
    is_overdue,
    num_postponements,
    labels,
    priority,
    priority_label
from snapshots
