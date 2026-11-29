-- Helpers to read the bronze tables, whose documents keep the raw values as text or JSON numbers.

-- The documents of the latest batch exported for a collection: older batches stay in bronze as history.
{% macro current_batch(collection) -%}
    select doc
    from {{ source('bronze', collection) }}
    where load_id = (select load_id from {{ source('bronze', collection) }} order by loaded_at desc limit 1)
{%- endmacro %}

-- A number, or null when the raw value is missing or not a number (instead of failing the whole model).
{% macro to_float(text) -%}
    (case when ({{ text }}) ~ '^\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$' then ({{ text }})::double precision end)
{%- endmacro %}

{% macro to_int(text) -%}
    round({{ to_float(text) }})::bigint
{%- endmacro %}

-- A year-month-day date, ignoring the fraction of day Sentry appends ("2090-01-01.12", "2020-10-3.80160").
{% macro to_date(text) -%}
    (case when split_part({{ text }}, '.', 1) ~ '^\d{4}-\d{1,2}-\d{1,2}$' then split_part({{ text }}, '.', 1)::date end)
{%- endmacro %}
