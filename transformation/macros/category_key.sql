{% macro category_key(major_category, minor_category) -%}
    md5(to_json([{{ major_category }}, {{ minor_category }}])::varchar)
{%- endmacro %}
