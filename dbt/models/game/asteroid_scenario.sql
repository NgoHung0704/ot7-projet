-- One asteroid still on Sentry's list striking one impact city, as the game draws it. The game reads only these
-- views, as the read-only role game_reader: the tables behind them can change without breaking it.
select
    toll.des,
    coalesce(asteroid.fullname, toll.des) as asteroid_name,
    asteroid.diameter_m,
    asteroid.entry_speed_kms,
    toll.impact_date,
    city.geonameid,
    city.name as city,
    city.country_name as country,
    city.population,
    city.latitude,
    city.longitude,
    toll.deaths,
    toll.damage_usd,
    toll.magnitude,
    toll.peak_wind_kmh as max_wind_kmh,
    toll.shaking_class,
    toll.wind_class
from {{ source('simulation', 'event_toll') }} as toll
join {{ ref('stg_asteroid') }} as asteroid on asteroid.des = toll.des
join {{ ref('stg_city') }} as city on city.geonameid = toll.geonameid
-- NOT IN rather than NOT EXISTS: the planner takes the anti-join to keep almost no row and picks nested loops,
-- 30 s per draw on 356,000 scenarios. des is a primary key, so NOT IN never meets a NULL.
where toll.des not in (select des from {{ ref('stg_asteroid_removed') }})
