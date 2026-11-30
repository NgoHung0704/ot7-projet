{{ config(materialized='view') }}
select player.player_id
from {{ ref('fact_round') }} as round
join {{ ref('dim_player') }} as player on player.player_key = round.player_key
group by player.player_id
having bool_and(round.correct_deaths)
   and bool_and(coalesce(round.correct_damage, true))
