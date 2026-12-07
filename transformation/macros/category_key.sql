{#-
    Surrogate key of a MoneyForward category: the hash of its (major, minor) pair
    (docs/references/data-modeling.md). The pair goes in as a JSON list so that NULL,
    '' and values across the separator stay distinct, and a NULL part gives a key.
    dim_category and the facts use this one expression.
-#}
{% macro category_key(major_category, minor_category) -%}
    md5(to_json([{{ major_category }}, {{ minor_category }}])::varchar)
{%- endmacro %}
