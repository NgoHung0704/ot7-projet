-- A model configured with schema "silver" goes to schema silver, not to dbt's default "public_silver".
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}
