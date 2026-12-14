{#-
    Columns shared by todoist__tasks and todoist__completed_tasks: the API returns both as
    the same object. due.date is a date (all day), a time without a zone (floating) or a UTC
    time with due.timezone set (docs/references/api/todoist.md).
-#}
{% macro todoist_task_columns() -%}
    id as task_id,
    user_id,
    project_id,
    section_id,
    parent_id,
    content,
    description,
    labels::varchar[] as labels,
    priority,
    case
        when (due ->> 'timezone') is null then left(due ->> 'date', 10)::date
        else {{ tokyo_date(utc_timestamp("due ->> 'date'")) }}
    end as due_date,
    case
        when (due ->> 'timezone') is null and length(due ->> 'date') > 10 then (due ->> 'date')::timestamp
    end as due_local_datetime,
    case when (due ->> 'timezone') is not null then {{ utc_timestamp("due ->> 'date'") }} end as due_at,
    due ->> 'timezone' as due_timezone,
    due ->> 'string' as due_string,
    due ->> 'lang' as due_lang,
    (due ->> 'is_recurring')::boolean as is_recurring,
    (deadline ->> 'date')::date as deadline_date,
    deadline ->> 'lang' as deadline_lang,
    (duration ->> 'amount')::bigint as duration_amount,
    duration ->> 'unit' as duration_unit,
    checked as is_completed,
    is_deleted,
    is_collapsed,
    added_at,
    updated_at,
    completed_at,
    added_by_uid,
    assigned_by_uid,
    responsible_uid,
    completed_by_uid,
    completed_count as num_completions,
    postponed_count as num_postponements,
    note_count as num_notes,
    child_order,
    day_order,
    order_key
{%- endmacro %}
