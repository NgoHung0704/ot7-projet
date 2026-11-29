-- A BIGINT surrogate key computed from the natural key: the same row always gets the same key, so the gold
-- tables can be rebuilt while the incremental facts keep pointing to the right dimension rows.
{% macro surrogate_key(natural_key) -%}
    ('x' || left(md5({{ natural_key }}), 15))::bit(60)::bigint
{%- endmacro %}
