with project_ids as (
    select project_id from {{ ref('todoist__projects') }}
    union
    select project_id from {{ ref('todoist__tasks') }}
    union
    select parent_project_id as project_id
    from {{ ref('todoist__activities') }}
    where object_type = 'item' and event_type = 'completed'
),

snapshot_names as (
    select
        project_id,
        name
    from {{ ref('todoist__projects') }}
    qualify row_number() over (partition by project_id order by snapshot_date desc) = 1
),

logged_names as (
    select
        object_id as project_id,
        name
    from {{ ref('todoist__activities') }}
    where object_type = 'project'
    qualify row_number() over (
        partition by object_id
        order by occurred_at desc, activity_id::hugeint desc
    ) = 1
),

dim as (
    select
        project_ids.project_id,
        md5(project_ids.project_id) as project_key,
        -- name comes from a struct because SQLFluff rejects it as an alias, as in silver.
        { 'name': coalesce(snapshot_names.name, logged_names.name) } as texts
    from project_ids
    left join snapshot_names on project_ids.project_id = snapshot_names.project_id
    left join logged_names on project_ids.project_id = logged_names.project_id
    where project_ids.project_id is not null
)

select
    dim.project_key,
    dim.project_id,
    texts.name
from dim
