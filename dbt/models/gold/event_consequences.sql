-- City impacts are alternative scenarios, so average their consequences instead of adding them together.
{{ config(materialized='view') }}
select event.event_key, event.event_id, event.event_name, event.origin,
    count(*) as scenarios,
    count(toll.deaths) as known_death_scenarios,
    count(toll.damage_usd) as known_damage_scenarios,
    avg(toll.deaths::numeric) as avg_deaths,
    avg(toll.damage_usd::numeric) as avg_damage_usd
from {{ ref('dim_event') }} as event
join {{ ref('fact_event_toll') }} as toll on toll.event_key = event.event_key
where event.is_current
group by event.event_key, event.event_id, event.event_name, event.origin
