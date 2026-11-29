-- Accuracy uses the recorded answers as played, excluding damage questions that were not asked.
{{ config(materialized='view') }}
select
    count(*) as rounds,
    count(correct_deaths) as death_answers,
    count(correct_damage) as damage_answers,
    avg(correct_deaths::numeric) as death_accuracy,
    avg(correct_damage::numeric) as damage_accuracy,
    (coalesce(sum(correct_deaths), 0) + coalesce(sum(correct_damage), 0))::numeric
        / nullif(count(correct_deaths) + count(correct_damage), 0) as overall_answer_accuracy
from {{ ref('fact_round') }}
