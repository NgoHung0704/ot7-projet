-- Referential check of the report: a round whose asteroid, city, disaster or player version is unknown to the
-- star schema is missing from fact_round (e.g. an asteroid Sentry removed after the round). Returns those
-- rounds, as a warning: they are reported without blocking the refresh.
{{ config(tags=['gold'], severity='warn') }}

select round.round_id, round.asteroid_des, round.geonameid, round.dis_no, round.player_id
from {{ ref('stg_round') }} as round
where round.round_id not in (select round_id from {{ ref('fact_round') }})
