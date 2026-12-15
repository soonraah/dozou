with items as (
    select
        snapshot_date,
        unnest(karma_update_reasons::json[]) as item,
        generate_subscripts(karma_update_reasons::json[], 1) as update_no
    from {{ source('todoist', 'productivity_stats') }}
)

select
    snapshot_date,
    update_no,
    {{ utc_timestamp("item ->> 'time'") }} as updated_at,
    (item ->> 'new_karma')::double as new_karma,
    (item ->> 'positive_karma')::double as positive_karma,
    (item ->> 'negative_karma')::double as negative_karma,
    (item -> 'positive_karma_reasons')::bigint[] as positive_karma_reasons,
    (item -> 'negative_karma_reasons')::bigint[] as negative_karma_reasons
from items
