{% macro utc_timestamp(expression) -%}
    strptime({{ expression }}, ['%Y-%m-%dT%H:%M:%S.%fZ', '%Y-%m-%dT%H:%M:%SZ']) at time zone 'UTC'
{%- endmacro %}
