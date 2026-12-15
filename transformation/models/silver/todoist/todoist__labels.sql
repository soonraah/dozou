select
    snapshot_date,
    id as label_id,
    name,
    color,
    is_favorite,
    "order" as label_order,
    order_key
from {{ source('todoist', 'labels') }}
