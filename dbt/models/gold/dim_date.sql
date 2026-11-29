-- Every date a fact refers to: a disaster's start, an asteroid's most probable impact, a round played.
with dates as (
    select start_date as full_date from {{ ref('stg_disaster') }}
    union
    select impact_date from {{ source('simulation', 'event_toll') }}
    union
    select played_at::date from {{ ref('stg_round') }}
)

select
    to_char(full_date, 'YYYYMMDD')::integer as date_key,
    full_date,
    extract(day from full_date)::smallint as day,
    extract(month from full_date)::smallint as month,
    extract(year from full_date)::smallint as year,
    (extract(year from full_date)::smallint / 10 * 10)::smallint as decade
from dates
