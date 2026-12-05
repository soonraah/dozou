select
    example_id,
    label
from {{ ref('sample__examples') }}
