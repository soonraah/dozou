{% macro tokyo_date(expression) -%}
    (({{ expression }}) at time zone 'Asia/Tokyo')::date
{%- endmacro %}
