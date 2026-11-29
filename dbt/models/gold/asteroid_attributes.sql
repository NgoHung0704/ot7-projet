-- What the snapshot of the asteroids watches: Sentry's size, mass and entry speed, and the intensity the
-- simulation computes from them (it does not depend on the city struck, so any scenario gives it).
-- Removed asteroids are left out, so the snapshot closes their current version.
{{ config(materialized='view') }}

with intensity as (
    select distinct on (des) des, magnitude, peak_wind_kmh, shaking_class, wind_class
    from {{ source('simulation', 'event_toll') }}
    order by des
)

select
    asteroid.des,
    asteroid.fullname,
    asteroid.diameter_m,
    asteroid.mass_kg,
    asteroid.entry_speed_kms,
    asteroid.impact_probability,
    intensity.magnitude,
    intensity.peak_wind_kmh as max_wind_kmh,
    intensity.shaking_class,
    intensity.wind_class
from {{ ref('stg_asteroid') }} as asteroid
join intensity on intensity.des = asteroid.des
where asteroid.des not in (select des from {{ ref('stg_asteroid_removed') }})
