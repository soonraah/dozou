{#-
    Table name of a model: its name without the leading <domain>__
    (docs/references/naming.md). The domain is the directory under the layer, so
    models/silver/finance/finance__transactions.sql -> transactions.
    Other nodes keep dbt's default.
-#}
{% macro generate_alias_name(custom_alias_name=none, node=none) -%}
    {%- if node.resource_type != 'model' -%}
        {{ default__generate_alias_name(custom_alias_name, node) }}
    {%- else -%}
        {%- if custom_alias_name is not none -%}
            {{ exceptions.raise_compiler_error(
                "dozou naming rule: " ~ node.original_file_path
                ~ " sets alias; the table name comes from the model name") }}
        {%- endif -%}
        {#- Checked again here: dbt may resolve the alias before the schema. -#}
        {%- set domain = node.fqn[2] if node.fqn | length >= 4 else none -%}
        {%- set prefix = domain ~ '__' -%}
        {%- if domain is none or not node.name.startswith(prefix) or node.name == prefix -%}
            {{ exceptions.raise_compiler_error(
                "dozou naming rule: " ~ node.original_file_path
                ~ " must be named <domain>__<table> with <domain> its directory under the layer") }}
        {%- endif -%}
        {{ node.name[prefix | length:] }}
    {%- endif -%}
{%- endmacro %}
