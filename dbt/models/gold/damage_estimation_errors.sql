-- Join the asteroid's exact city/version; missing tolls cannot establish whether the error exceeds $10M.
{{ config(materialized='view') }}
with gaps as (
    select round.correct_damage,
        abs(asteroid.damage_usd::numeric - disaster.damage_usd::numeric) as damage_gap_usd
    from {{ ref('fact_round') }} as round
    left join {{ ref('fact_event_toll') }} as asteroid
        on asteroid.event_key = round.asteroid_event_key and asteroid.location_key = round.location_key
    left join {{ ref('fact_event_toll') }} as disaster on disaster.event_key = round.disaster_event_key
), counts as (
    select
        count(correct_damage) as damage_answers,
        count(*) filter (where correct_damage is false) as wrong_damage_answers,
        count(*) filter (where correct_damage is false and damage_gap_usd > 10000000) as large_error_answers,
        count(*) filter (where correct_damage is false and damage_gap_usd is null) as unverifiable_wrong_answers
    from gaps
)
select *,
    case when unverifiable_wrong_answers = 0 then
        large_error_answers::numeric / nullif(wrong_damage_answers, 0)
    end as large_error_share_of_wrong_answers
from counts
