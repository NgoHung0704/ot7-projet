-- One row per game round: the current synthetic sample (raw.game_rounds, written by generate_rounds) and every
-- round played in the game (raw.played_rounds), which only ever adds up. Both have the same fields.
-- correct_deaths is always set (the deaths question is asked in every round); correct_damage is null when damage
-- was not asked.
with rounds as (
    select (doc ->> 'round_id')::bigint as round_id, true as is_synthetic, doc
    from ({{ current_batch('game_rounds') }}) as batch
    union all
    -- The game identifies a round by a UUID; the hash keeps round_id a BIGINT.
    select {{ surrogate_key("doc ->> 'round_id'") }}, false, doc
    from {{ source('bronze', 'played_rounds') }}
)

select
    round_id,
    is_synthetic,
    doc ->> 'player_id' as player_id,
    doc ->> 'player_country' as player_country,
    doc ->> 'player_level' as player_level,
    (doc ->> 'player_signup_date')::date as player_signup_date,
    (doc ->> 'played_at')::timestamp as played_at,  -- UTC
    doc ->> 'asteroid_des' as asteroid_des,
    (doc ->> 'geonameid')::bigint as geonameid,
    doc ->> 'dis_no' as dis_no,
    (doc ->> 'chose_asteroid_deaths')::boolean as chose_asteroid_deaths,
    (doc ->> 'correct_deaths')::boolean as correct_deaths,
    (doc ->> 'chose_asteroid_damage')::boolean as chose_asteroid_damage,  -- null when damage was not asked
    (doc ->> 'correct_damage')::boolean as correct_damage,
    (doc ->> 'response_time_s')::double precision as response_time_s
from rounds
