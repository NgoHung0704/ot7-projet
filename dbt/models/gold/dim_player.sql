-- The players, SCD Type 2 on their level: one version per stretch of rounds at the same level, so a round
-- points to the level its player had when playing. Country and signup date are Type 1, from the latest round.
with ordered as (
    select
        player_id,
        player_level,
        played_at::date as played_on,
        player_signup_date,
        lag(player_level) over (partition by player_id order by played_at, round_id) as previous_level
    from {{ ref('stg_round') }}
),

level_starts as (
    select
        player_id,
        player_level as level,
        played_on as first_played_on,
        row_number() over (partition by player_id order by played_on) as version_number,
        lead(played_on) over (partition by player_id order by played_on) as next_start
    from ordered
    where previous_level is distinct from player_level
),

latest as (
    select distinct on (player_id) player_id, player_country, player_signup_date
    from {{ ref('stg_round') }}
    order by player_id, played_at desc, round_id desc
),

versions as (
    select
        level_starts.player_id,
        latest.player_country as country,
        level_starts.level,
        latest.player_signup_date as signup_date,
        -- A player is a beginner from signup, not from their first round.
        case when version_number = 1 then least(latest.player_signup_date, first_played_on)
             else first_played_on end as valid_from,
        coalesce(next_start, date '9999-12-31') as valid_to
    from level_starts
    join latest on latest.player_id = level_starts.player_id
)

select
    {{ surrogate_key("player_id || '|' || valid_from") }} as player_key,
    player_id,
    country,
    level,
    signup_date,
    valid_from,
    valid_to,
    valid_to = date '9999-12-31' as is_current
from versions
