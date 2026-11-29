-- Q3 compares alternative city scenarios by their average toll, weighted by Earth-impact probability.
{{ config(materialized='view') }}

select
    event.event_key,
    event.event_id,
    event.event_name,
    event.diameter_m,
    event.impact_probability,
    avg(toll.deaths) as avg_deaths,
    event.impact_probability * avg(toll.deaths) as risk_weighted_deaths
from {{ ref('fact_event_toll') }} as toll
join {{ ref('dim_event') }} as event on event.event_key = toll.event_key
where event.origin = 'Simulated' and event.is_current
group by event.event_key, event.event_id, event.event_name, event.diameter_m, event.impact_probability
order by risk_weighted_deaths desc nulls last, event.event_id, event.event_key
limit 10
