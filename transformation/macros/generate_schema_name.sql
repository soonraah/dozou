{#-
    Schema of a model, from its path: models/<layer>/<domain>/ -> <prefix>_<domain>
    (docs/references/naming.md). Models that do not fit fail to compile instead of
    landing in a schema outside the rules. Other nodes keep dbt's default.
-#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if node.resource_type != 'model' -%}
        {{ default__generate_schema_name(custom_schema_name, node) }}
    {%- else -%}
        {%- set prefixes = {'silver': 'slv', 'gold': 'gld', 'platinum': 'plt'} -%}
        {%- set fqn = node.fqn -%}
        {%- if custom_schema_name is not none -%}
            {{ exceptions.raise_compiler_error(
                "dozou naming rule: " ~ node.original_file_path
                ~ " sets schema; the schema comes from models/<layer>/<domain>/") }}
        {%- endif -%}
        {%- if fqn | length < 4 or fqn[1] not in prefixes -%}
            {{ exceptions.raise_compiler_error(
                "dozou naming rule: " ~ node.original_file_path
                ~ " must be under models/<layer>/<domain>/ with <layer> one of "
                ~ prefixes.keys() | sort | join(', ')) }}
        {%- endif -%}
        {{ prefixes[fqn[1]] }}_{{ fqn[2] }}
    {%- endif -%}
{%- endmacro %}
