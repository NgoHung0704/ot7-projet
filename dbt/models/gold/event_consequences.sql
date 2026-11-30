{{ config(materialized='view') }}
select
    round(avg(toll.damage_usd)::numeric, 0) as avg_damage_usd
from {{ ref('fact_event_toll') }} as toll
join {{ ref('dim_location') }} as location
  on location.location_key = toll.location_key
where location.country = 'France'
