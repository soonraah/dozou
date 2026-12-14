{#-
    Date in Japan of a TIMESTAMPTZ expression. Silver is made of views, so a plain cast
    would follow the TimeZone of whoever reads them (docs/references/data-modeling.md).
-#}
{% macro tokyo_date(expression) -%}
    (({{ expression }}) at time zone 'Asia/Tokyo')::date
{%- endmacro %}
