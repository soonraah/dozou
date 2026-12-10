select distinct
    {{ category_key('major_category', 'minor_category') }} as category_key,
    major_category,
    minor_category
from {{ ref('money_forward__transactions') }}
