-- Every event of the game: the historical disasters (Type 1: EM-DAT corrections overwrite them) and every
-- version of the asteroids (Type 2, from the asteroid_versions snapshot). The name and the impact probability of
-- an asteroid are Type 1: the latest Sentry value overwrites all its versions.
with historical as (
    select
        {{ surrogate_key("'Historical|' || disaster.dis_no") }} as event_key,
        disaster.dis_no as event_id,
        coalesce(disaster.event_name,
                 coalesce(disaster.disaster_type, 'Unknown type') || ' in ' || coalesce(disaster.country, 'an unknown country'))
            as event_name,
        'Historical' as origin,
        coalesce(disaster.disaster_type, 'Unknown type') as disaster_type,
        intensity.magnitude,
        intensity.max_wind_kmh,
        coalesce(intensity.shaking_class, 'Not applicable') as shaking_class,
        coalesce(intensity.wind_class, 'Not applicable') as wind_class,
        null::double precision as diameter_m,
        null::double precision as mass_kg,
        null::double precision as entry_speed_kms,
        null::double precision as impact_probability,
        disaster.start_date as valid_from,
        date '9999-12-31' as valid_to,
        true as is_current
    from {{ ref('stg_disaster') }} as disaster
    left join {{ source('simulation', 'historical_intensity') }} as intensity on intensity.dis_no = disaster.dis_no
),

simulated as (
    select
        {{ surrogate_key("version.dbt_scd_id") }} as event_key,
        version.des as event_id,
        coalesce(latest.fullname, version.fullname) as event_name,
        'Simulated' as origin,
        'Impact' as disaster_type,
        version.magnitude,
        version.max_wind_kmh,
        version.shaking_class,
        version.wind_class,
        version.diameter_m,
        version.mass_kg,
        version.entry_speed_kms,
        coalesce(latest.impact_probability, version.impact_probability) as impact_probability,
        version.dbt_valid_from::date as valid_from,
        coalesce(version.dbt_valid_to::date, date '9999-12-31') as valid_to,
        version.dbt_valid_to is null as is_current
    from {{ ref('asteroid_versions') }} as version
    left join {{ ref('stg_asteroid') }} as latest on latest.des = version.des
)

select * from historical
union all
select * from simulated
