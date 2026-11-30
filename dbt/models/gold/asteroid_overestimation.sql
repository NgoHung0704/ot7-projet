{{ config(materialized='view') }}
select
    player.level,
    round(avg(fact.response_time_s)::numeric, 2) as mean_response_time
from {{ ref('fact_round') }} as fact
join {{ ref('dim_player') }} as player
  on player.player_key = fact.player_key
group by player.level
