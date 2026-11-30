{{ config(materialized='view') }}
select
    round(avg((abs(asteroid.damage_usd - disaster.damage_usd) > 100000000)::integer), 2)
        as large_error_proportion
from {{ ref('fact_round') }} as round
join {{ ref('fact_event_toll') }} as asteroid
  on asteroid.event_key = round.asteroid_event_key
 and asteroid.location_key = round.location_key
join {{ ref('fact_event_toll') }} as disaster
  on disaster.event_key = round.disaster_event_key
where round.correct_damage is false
