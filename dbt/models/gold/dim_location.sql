-- Where an event happened: an impact city, or the whole country of a historical disaster (EM-DAT records a
-- country, not a point). Type 1: names and coordinates are only ever corrected.
select
    {{ surrogate_key("'City|' || geonameid") }} as location_key,
    geonameid::text as location_id,
    name as city,
    country_name as country,
    latitude,
    longitude
from {{ ref('stg_city') }}

union all

select
    {{ surrogate_key("'Country|' || iso3") }} as location_key,
    iso3 as location_id,
    'Whole country' as city,
    country,
    null::double precision as latitude,
    null::double precision as longitude
from (
    -- One row per code even if EM-DAT spelled the country two ways.
    select distinct on (iso3) iso3, country
    from {{ ref('stg_disaster') }}
    where iso3 is not null
    order by iso3, country
) as countries
