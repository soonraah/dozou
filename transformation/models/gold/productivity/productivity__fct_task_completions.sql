with completion_events as (
    select
        *,
        lead(event_type) over (
            partition by object_id
            -- activity_id does not fit in 64 bits, and its text order breaks across digit lengths.
            order by occurred_at, activity_id::hugeint
        ) as next_event_type
    from {{ ref('todoist__activities') }}
    where object_type = 'item' and event_type in ('completed', 'uncompleted')
),

completions as (
    select
        *,
        md5(object_id) as task_key,
        md5(parent_project_id) as project_key,
        coalesce(is_recurring, false) as is_recurring_or_false,
        coalesce(is_overdue_at_completion, false) as is_overdue_or_false,
        'P' || (5 - priority) as priority_label
    from completion_events
    where event_type = 'completed' and next_event_type is distinct from 'uncompleted'
)

select
    activity_id,
    occurred_at,
    occurred_date,
    task_key,
    project_key,
    is_recurring_or_false as is_recurring,
    is_overdue_or_false as is_overdue_at_completion,
    labels,
    priority,
    priority_label
from completions
