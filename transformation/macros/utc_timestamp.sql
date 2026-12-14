{#-
    TIMESTAMPTZ of a UTC time that the Todoist API sends as text. A plain cast would read a
    time without the Z in the TimeZone of whoever reads the view; this fails on it instead.
-#}
{% macro utc_timestamp(expression) -%}
    strptime({{ expression }}, ['%Y-%m-%dT%H:%M:%S.%fZ', '%Y-%m-%dT%H:%M:%SZ']) at time zone 'UTC'
{%- endmacro %}
