with observations as (
    select
        task_id,
        content,
        due_string,
        added_at,
        parent_id,
        section_id,
        snapshot_date as observed_date,
        1 as source_rank,
        null::timestamptz as completed_at
    from {{ ref('todoist__tasks') }}

    union all

    -- A completion is observed at the same point as the snapshot of the next day.
    select
        task_id,
        content,
        due_string,
        added_at,
        parent_id,
        section_id,
        completed_date + 1 as observed_date,
        2 as source_rank,
        completed_at
    from {{ ref('todoist__completed_tasks') }}
),

latest_observations as (
    select *
    from observations
    qualify row_number() over (
        partition by task_id
        order by observed_date desc, source_rank asc, completed_at desc
    ) = 1
),

logged_tasks as (
    select
        object_id as task_id,
        content
    from {{ ref('todoist__activities') }}
    where object_type = 'item'
    qualify row_number() over (
        partition by object_id
        order by occurred_at desc, activity_id::hugeint desc
    ) = 1
),

tasks as (
    select
        task_id,
        content,
        due_string,
        added_at,
        parent_id,
        section_id
    from latest_observations

    union all

    select
        task_id,
        content,
        null as due_string,
        null as added_at,
        null as parent_id,
        null as section_id
    from logged_tasks
    where task_id not in (select o.task_id from latest_observations as o)
),

sections as (
    select
        section_id,
        name as section_name
    from {{ ref('todoist__sections') }}
    qualify row_number() over (partition by section_id order by snapshot_date desc) = 1
),

dim as (
    select
        tasks.*,
        sections.section_name,
        md5(tasks.task_id) as task_key,
        md5(tasks.parent_id) as parent_task_key
    from tasks
    left join sections on tasks.section_id = sections.section_id
)

select
    task_key,
    task_id,
    content,
    due_string,
    added_at,
    parent_task_key,
    section_name
from dim
