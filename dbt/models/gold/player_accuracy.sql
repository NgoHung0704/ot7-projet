{{ config(materialized='view') }}
select
    round(avg(
        (correct_deaths and coalesce(correct_damage, true))::integer
    ), 2) as overall_accuracy
from {{ ref('fact_round') }}
