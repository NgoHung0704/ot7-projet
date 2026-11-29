-- Only sudden, local disasters with a known death toll: a decade-long famine is no match for an impact.
select
    disaster.dis_no,
    disaster.event_name,
    disaster.disaster_type,
    disaster.country,
    extract(year from disaster.start_date)::integer as year,
    disaster.deaths,
    disaster.damage_adjusted_usd as damage_usd,
    intensity.magnitude,
    intensity.max_wind_kmh,
    coalesce(intensity.shaking_class, 'Not applicable') as shaking_class,
    coalesce(intensity.wind_class, 'Not applicable') as wind_class
from {{ ref('stg_disaster') }} as disaster
left join {{ source('simulation', 'historical_intensity') }} as intensity on intensity.dis_no = disaster.dis_no
where disaster.deaths is not null
  and (disaster.disaster_type in ('Earthquake', 'Storm', 'Flood', 'Volcanic activity')
       or disaster.disaster_type like 'Mass movement%'
       or disaster.disaster_type like 'Explosion%'
       or disaster.disaster_subgroup = 'Industrial accident')
