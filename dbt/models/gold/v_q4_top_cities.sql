-- Q4 is parameterized by asteroid: keep its top ten cities separately, never a global top ten.
{{ config(materialized='view') }}

with ranked as (
    select
        event.event_key,
        event.event_id,
        event.event_name,
        location.location_key,
        location.city,
        location.country,
        toll.deaths,
        event.impact_probability,
        event.impact_probability * toll.deaths as risk_weighted_deaths,
        row_number() over (
            partition by event.event_key
            order by event.impact_probability * toll.deaths desc nulls last, location.location_key
        ) as city_rank
    from {{ ref('fact_event_toll') }} as toll
    join {{ ref('dim_event') }} as event on event.event_key = toll.event_key
    join {{ ref('dim_location') }} as location on location.location_key = toll.location_key
    where event.origin = 'Simulated' and event.is_current
)

select event_key, event_id, event_name, location_key, city, country, deaths,
       impact_probability, risk_weighted_deaths, city_rank
from ranked
where city_rank <= 10
order by event_id, event_key, city_rank
