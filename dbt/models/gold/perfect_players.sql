-- Group all SCD versions of an account; require a damage answer to establish perfection on both topics.
-- correct_deaths is never null, so count(correct_deaths) = count(*) always holds; it is kept as an explicit
-- guard. correct_damage is null when damage was not asked, hence the count > 0 before bool_and.
{{ config(materialized='view') }}
select player.player_id, count(*) as rounds,
    count(round.correct_damage) as damage_answers
from {{ ref('fact_round') }} as round
join {{ ref('dim_player') }} as player on player.player_key = round.player_key
group by player.player_id
having count(round.correct_deaths) = count(*) and bool_and(round.correct_deaths)
    and count(round.correct_damage) > 0 and bool_and(round.correct_damage)
