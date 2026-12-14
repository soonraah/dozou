with parsed as (
    select
        *,
        from_json(extra_data, '{"name": "VARCHAR", "content": "VARCHAR"}') as texts
    from {{ source('todoist', 'activities') }}
),

-- name and content come from a struct because SQLFluff rejects them as aliases.
activities as (
    select
        parsed.*,
        texts.name,
        texts.content
    from parsed
)

select
    id as activity_id,
    event_date as occurred_at,
    {{ tokyo_date('event_date') }} as occurred_date,
    object_type,
    object_id,
    event_type,
    parent_project_id,
    parent_item_id,
    initiator_id,
    name,
    content,
    extra_data_id,
    extra_data,
    extra_data ->> 'last_name' as last_name,
    extra_data ->> 'last_content' as last_content,
    extra_data ->> 'description' as description,
    extra_data ->> 'last_description' as last_description,
    (extra_data -> 'labels')::varchar[] as labels,
    (extra_data -> 'last_labels')::varchar[] as last_labels,
    (extra_data ->> 'priority')::bigint as priority,
    (extra_data ->> 'last_priority')::bigint as last_priority,
    (extra_data ->> 'is_recurring')::boolean as is_recurring,
    (extra_data ->> 'was_overdue')::boolean as is_overdue_at_completion,
    (extra_data ->> 'has_time')::boolean as has_time,
    {{ utc_timestamp("extra_data ->> 'due_date'") }} as due_at,
    {{ tokyo_date(utc_timestamp("extra_data ->> 'due_date'")) }} as due_date,
    {{ utc_timestamp("extra_data ->> 'last_due_date'") }} as last_due_at,
    {{ tokyo_date(utc_timestamp("extra_data ->> 'last_due_date'")) }} as last_due_date,
    {{ utc_timestamp("extra_data ->> 'completed_due_date'") }} as completed_due_at,
    {{ tokyo_date(utc_timestamp("extra_data ->> 'completed_due_date'")) }} as completed_due_date,
    extra_data ->> 'completed_due_date_local' as completed_due_local_raw,
    extra_data ->> 'completed_date_source' as completed_date_source,
    extra_data ->> 'deadline' as deadline_raw,
    extra_data ->> 'last_deadline' as last_deadline_raw,
    (extra_data ->> 'duration')::bigint as duration_amount,
    extra_data ->> 'duration_unit' as duration_unit,
    (extra_data ->> 'last_duration')::bigint as last_duration_amount,
    extra_data ->> 'last_duration_unit' as last_duration_unit,
    extra_data ->> 'source_project_id' as source_project_id,
    extra_data ->> 'destination_project_id' as destination_project_id,
    extra_data ->> 'section_id' as section_id,
    extra_data ->> 'last_section_id' as last_section_id,
    extra_data ->> 'responsible_uid' as responsible_uid,
    extra_data ->> 'last_responsible_uid' as last_responsible_uid,
    extra_data ->> 'added_by_uid' as added_by_uid,
    extra_data ->> 'date_added' as added_raw,
    extra_data ->> 'client' as client,
    (extra_data ->> 'note_count')::bigint as num_notes,
    (extra_data ->> 'child_order')::bigint as child_order
from activities
