-- Consistency check of the report: correct_deaths and correct_damage must agree with the deaths and damage of
-- the two events in fact_event_toll, and damage is asked exactly when EM-DAT has a damage figure.
-- Returns the rounds that disagree. A warning, not an error: when Sentry revises an asteroid, rounds played on
-- its former tolls disagree until the sample of rounds is generated again, and the gold layer must still refresh.
{{ config(tags=['gold'], severity='warn') }}

select round.round_id
from {{ ref('fact_round') }} as round
join {{ ref('fact_event_toll') }} as asteroid
  on asteroid.event_key = round.asteroid_event_key and asteroid.location_key = round.location_key
join {{ ref('fact_event_toll') }} as disaster on disaster.event_key = round.disaster_event_key
where round.correct_deaths <> (round.chose_asteroid_deaths = (asteroid.deaths > disaster.deaths)::int)::int
   or (round.correct_damage is null) <> (disaster.damage_usd is null)
   or round.correct_damage <> (round.chose_asteroid_damage = (asteroid.damage_usd > disaster.damage_usd)::int)::int
