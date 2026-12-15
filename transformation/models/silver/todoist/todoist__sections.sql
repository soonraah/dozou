select
    snapshot_date,
    id as section_id,
    project_id,
    user_id,
    name,
    description,
    is_archived,
    is_deleted,
    is_collapsed,
    added_at,
    updated_at,
    archived_at,
    section_order,
    order_key
from {{ source('todoist', 'sections') }}
