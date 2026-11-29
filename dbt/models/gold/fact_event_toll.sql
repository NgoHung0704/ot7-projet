-- Grain: one event at one place, either one historical disaster in one country (one EM-DAT record), or one
-- asteroid version striking one city. Simulated tolls are alternative scenarios: aggregate them with AVG or
-- MAX, never SUM.
--
-- Incremental: each run upserts the tolls of the current events, so the scenarios of older asteroid versions
-- stay. A scenario the simulation no longer computes (a city dropped from silver) is deleted, so it leaves the
-- averages.
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['event_key', 'location_key'],
    indexes=[{'columns': ['event_key']}, {'columns': ['location_key']}, {'columns': ['date_key']}],
    post_hook="""
        delete from {{ this }} as fact
        using {{ ref('dim_event') }} as event, {{ ref('dim_location') }} as location
        where fact.event_key = event.event_key and fact.location_key = location.location_key
          and event.is_current and event.origin = 'Simulated'
          and not exists (select 1 from {{ source('simulation', 'event_toll') }} as toll
                          where toll.des = event.event_id and toll.geonameid::text = location.location_id)
    """
) }}

select
    event.event_key,
    location.location_key,
    to_char(disaster.start_date, 'YYYYMMDD')::integer as date_key,
    disaster.deaths::integer as deaths,  -- null when EM-DAT has no figure
    disaster.damage_adjusted_usd as damage_usd  -- null when EM-DAT has no figure
from {{ ref('stg_disaster') }} as disaster
join {{ ref('dim_event') }} as event on event.event_id = disaster.dis_no and event.origin = 'Historical'
join {{ ref('dim_location') }} as location on location.location_id = disaster.iso3

union all

select
    event.event_key,
    location.location_key,
    to_char(toll.impact_date, 'YYYYMMDD')::integer as date_key,
    toll.deaths::integer as deaths,
    toll.damage_usd
from {{ source('simulation', 'event_toll') }} as toll
join {{ ref('dim_event') }} as event
  on event.event_id = toll.des and event.origin = 'Simulated' and event.is_current
join {{ ref('dim_location') }} as location on location.location_id = toll.geonameid::text
