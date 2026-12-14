select
    snapshot_date,
    {{ todoist_task_columns() }}
from {{ source('todoist', 'tasks') }}
