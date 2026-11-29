-- The impact cities of the game: the most populous cities of each continent, plus the large capitals, each with
-- the GEM building exposure of its region. When the region cannot be matched, only the per-occupant replacement
-- cost falls back to the country (a whole country's totals would mislead: all of India for Delhi). A city whose
-- country has no GEM exposure is left out.
with countries as (
    select
        doc ->> 'ISO' as iso2,
        doc ->> 'ISO3' as iso3,
        doc ->> 'Country' as country_name,
        doc ->> 'Continent' as continent
    from ({{ current_batch('geonames_countries') }}) as batch
),

regions as (
    select doc ->> 'code' as admin1_code, doc ->> 'name' as name, doc ->> 'asciiname' as ascii_name
    from ({{ current_batch('geonames_admin1') }}) as batch
),

cities as (
    select
        (doc ->> 'geonameid')::bigint as geonameid,
        doc ->> 'name' as name,
        doc ->> 'asciiname' as ascii_name,
        doc ->> 'country code' as country_iso2,
        doc ->> 'admin1 code' as admin1,
        {{ to_float("doc ->> 'latitude'") }} as latitude,
        {{ to_float("doc ->> 'longitude'") }} as longitude,
        {{ to_int("doc ->> 'population'") }} as population,
        doc ->> 'feature code' = 'PPLC' as is_capital
    from ({{ current_batch('geonames_cities') }}) as batch
),

ranked as (
    select
        cities.*,
        countries.continent,
        row_number() over (partition by countries.continent order by coalesce(cities.population, 0) desc) as rank
    from cities
    left join countries on countries.iso2 = cities.country_iso2
),

selected as (
    select *
    from ranked
    where (continent in ('EU', 'AS', 'NA', 'SA', 'AF', 'OC') and rank <= {{ var('cities_per_continent') }})
       or (is_capital and coalesce(population, 0) >= {{ var('capital_min_population') }})
),

-- GEM's World file repeats every country's regions: batches ingested before it was excluded still hold it.
gem_rows as (
    select
        doc ->> 'ID_0' as iso3,
        doc ->> 'ID_1' as gem_id_1,
        doc ->> 'NAME_1' as name,
        coalesce({{ to_float("doc ->> 'OCCUPANTS_TOTAL'") }}, 0) as occupants,
        coalesce({{ to_float("doc ->> 'BUILDINGS'") }}, 0) as buildings,
        coalesce({{ to_float("doc ->> 'TOTAL_REPL_COST_USD'") }}, 0) as repl_cost_usd
    from ({{ current_batch('gem_exposure_adm1') }}) as batch
    where coalesce(doc -> '_meta' ->> 'url', '') not like '%/World/summaries/%'
),

gem_regions as (
    select
        iso3, gem_id_1,
        {{ normalize_region('max(name)') }} as normalized_name,
        sum(occupants) as occupants, sum(buildings) as buildings, sum(repl_cost_usd) as repl_cost_usd
    from gem_rows
    group by iso3, gem_id_1
),

gem_countries as (
    select iso3, sum(occupants) as occupants, sum(repl_cost_usd) as repl_cost_usd
    from gem_rows
    group by iso3
),

located as (
    select
        selected.*,
        countries.iso3 as country_iso3,
        countries.country_name,
        regions.admin1_code,
        regions.name as admin1_name,
        regions.ascii_name as admin1_ascii_name
    from selected
    left join countries on countries.iso2 = selected.country_iso2
    left join regions on regions.admin1_code = selected.country_iso2 || '.' || selected.admin1
    where countries.iso3 in (select iso3 from gem_countries)
),

-- Names to match against GEM, region names before the city's own name.
candidates as (
    select geonameid, country_iso3, priority, normalized_name
    from located
    cross join lateral (values
        (1, {{ normalize_region('located.admin1_ascii_name') }}),
        (2, {{ normalize_region('located.admin1_name') }}),
        (3, {{ normalize_region('located.name') }})
    ) as names (priority, normalized_name)
    where normalized_name <> ''
),

matches as (
    select
        candidates.geonameid,
        candidates.priority,
        count(*) filter (where gem.normalized_name = candidates.normalized_name) as equal_count,
        min(gem.gem_id_1) filter (where gem.normalized_name = candidates.normalized_name) as equal_id,
        count(*) filter (where gem.normalized_name <> ''
                           and least(length(gem.normalized_name), length(candidates.normalized_name)) >= 4
                           and (strpos(gem.normalized_name, candidates.normalized_name) > 0
                                or strpos(candidates.normalized_name, gem.normalized_name) > 0)) as contained_count,
        min(gem.gem_id_1) filter (where gem.normalized_name <> ''
                                    and least(length(gem.normalized_name), length(candidates.normalized_name)) >= 4
                                    and (strpos(gem.normalized_name, candidates.normalized_name) > 0
                                         or strpos(candidates.normalized_name, gem.normalized_name) > 0)) as contained_id
    from candidates
    join gem_regions as gem on gem.iso3 = candidates.country_iso3
    group by candidates.geonameid, candidates.priority
),

-- The first name that matches anything decides: equal names first, then one name containing the other. Several
-- GEM regions for that name means it is ambiguous ("Mexico City": "Ciudad de México" and the State of "México"),
-- so the city falls back to its country rather than to the wrong region.
matched_region as (
    select distinct on (geonameid)
        geonameid,
        case
            when equal_count > 0 then case when equal_count = 1 then equal_id end
            else case when contained_count = 1 then contained_id end
        end as gem_id_1
    from matches
    where equal_count > 0 or contained_count > 0
    order by geonameid, priority
)

select
    located.geonameid,
    located.name,
    located.ascii_name,
    located.country_iso2,
    located.country_iso3,
    located.country_name,
    located.continent,
    located.latitude,
    located.longitude,
    located.population,
    located.is_capital,
    located.admin1_code,
    located.admin1_name,
    case when region.gem_id_1 is not null then 'region' else 'country' end as gem_level,
    region.gem_id_1,
    region.occupants,  -- GEM region totals, null when gem_level = 'country'
    region.buildings,
    region.repl_cost_usd,
    case
        when region.gem_id_1 is not null then region.repl_cost_usd / nullif(region.occupants, 0)
        else country.repl_cost_usd / nullif(country.occupants, 0)
    end as repl_cost_per_occupant_usd
from located
left join matched_region on matched_region.geonameid = located.geonameid
left join gem_regions as region
       on region.iso3 = located.country_iso3 and region.gem_id_1 = matched_region.gem_id_1
join gem_countries as country on country.iso3 = located.country_iso3
