select
    {{ todoist_task_columns() }},
    {{ tokyo_date('completed_at') }} as completed_date
from {{ source('todoist', 'completed_tasks') }}
