-- One row per EM-DAT record. EM-DAT often lacks the day or the month of a disaster: the date then falls on the
-- 1st, and date_precision says how precise it really is. A record without a start year is left out.
with records as (
    select
        doc,
        {{ to_int("doc ->> 'Start Year'") }} as start_year,
        {{ to_int("doc ->> 'Start Month'") }} as start_month,
        {{ to_int("doc ->> 'Start Day'") }} as start_day
    from ({{ current_batch('emdat_events') }}) as batch
),

dated as (
    select
        *,
        case
            when start_month between 1 and 12 then
                case
                    when start_day between 1 and extract(day from make_date(start_year::int, start_month::int, 1)
                                                         + interval '1 month - 1 day')
                        then 'day'
                    else 'month'
                end
            else 'year'
        end as date_precision
    from records
    where start_year between 1 and 9999
)

select
    doc ->> 'DisNo' as dis_no,
    doc ->> 'Event Name' as event_name,
    doc ->> 'Disaster Group' as disaster_group,
    doc ->> 'Disaster Subgroup' as disaster_subgroup,
    doc ->> 'Disaster Type' as disaster_type,
    doc ->> 'Disaster Subtype' as disaster_subtype,
    doc ->> 'ISO' as iso3,  -- kept even for countries that no longer exist (SUN, YUG, ...)
    doc ->> 'Country' as country,
    doc ->> 'Subregion' as subregion,
    doc ->> 'Region' as region,
    case date_precision
        when 'day' then make_date(start_year::int, start_month::int, start_day::int)
        when 'month' then make_date(start_year::int, start_month::int, 1)
        else make_date(start_year::int, 1, 1)
    end as start_date,
    date_precision,
    {{ to_int("doc ->> 'Total Deaths'") }} as deaths,  -- null when EM-DAT has no figure, never 0
    -- EM-DAT damage is in thousands of US$
    round({{ to_float("doc ->> 'Total Damage (''000 US$)'") }} * 1000)::bigint as damage_usd,
    round({{ to_float("doc ->> 'Total Damage, Adjusted (''000 US$)'") }} * 1000)::bigint as damage_adjusted_usd,
    {{ to_float("doc ->> 'Magnitude'") }} as magnitude,
    doc ->> 'Magnitude Scale' as magnitude_scale,
    {{ to_float("doc ->> 'Latitude'") }} as latitude,
    {{ to_float("doc ->> 'Longitude'") }} as longitude
from dated
