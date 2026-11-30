-- Grain: one round played: one player compares one asteroid striking one city with one historical disaster.
-- The tolls themselves are read from fact_event_toll; whether each answer was right is kept as played, so a
-- later correction in EM-DAT or Sentry does not change the rounds already played.
-- correct_deaths is always TRUE or FALSE (the deaths question is asked in every round); correct_damage is null
-- when damage was not asked.
-- Rebuilt from the rounds of stg_round: the current synthetic sample, and every round played in the game.
{{ config(indexes=[{'columns': ['round_id'], 'unique': True}, {'columns': ['player_key']},
                   {'columns': ['asteroid_event_key']}, {'columns': ['disaster_event_key']}]) }}

select
    round.round_id,
    round.is_synthetic,
    player.player_key,
    to_char(round.played_at, 'YYYYMMDD')::integer as date_key,
    asteroid.event_key as asteroid_event_key,
    disaster.event_key as disaster_event_key,
    location.location_key,
    round.chose_asteroid_deaths,
    round.correct_deaths,
    round.chose_asteroid_damage,  -- null when damage was not asked
    round.correct_damage,
    round.response_time_s
from {{ ref('stg_round') }} as round
join {{ ref('dim_player') }} as player
  on player.player_id = round.player_id
 and round.played_at::date >= player.valid_from and round.played_at::date < player.valid_to
join {{ ref('dim_event') }} as asteroid
  on asteroid.event_id = round.asteroid_des and asteroid.origin = 'Simulated' and asteroid.is_current
join {{ ref('dim_event') }} as disaster on disaster.event_id = round.dis_no and disaster.origin = 'Historical'
join {{ ref('dim_location') }} as location on location.location_id = round.geonameid::text
