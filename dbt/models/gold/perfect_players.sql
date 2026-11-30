-- Group all SCD versions of an account; require a damage answer to establish perfection on both topics.
{{ config(materialized='view') }}
select player.player_id, count(*) as rounds,
    count(round.correct_damage) as damage_answers
from {{ ref('fact_round') }} as round
join {{ ref('dim_player') }} as player on player.player_key = round.player_key
group by player.player_id
having count(round.correct_deaths) = count(*) and bool_and(round.correct_deaths)
    and count(round.correct_damage) > 0 and bool_and(round.correct_damage)
