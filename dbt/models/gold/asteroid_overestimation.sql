-- In the game's tie-free comparisons, an incorrect asteroid choice means the historical disaster was worse.
{{ config(materialized='view') }}
select
    count(correct_deaths) as death_answers,
    count(*) filter (where chose_asteroid_deaths is true and correct_deaths is false) as overestimated_death_answers,
    (count(*) filter (where chose_asteroid_deaths is true and correct_deaths is false))::numeric
        / nullif(count(correct_deaths), 0) as overestimation_death_rate
from {{ ref('fact_round') }}
