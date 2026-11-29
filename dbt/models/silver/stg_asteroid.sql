-- One row per Sentry asteroid that can be simulated: its size, mass and entry speed, and the date of its most
-- probable virtual impact. An asteroid missing any of them is left out.
with objects as (
    select doc ->> 'des' as des, doc
    from ({{ current_batch('sentry_objects') }}) as batch
),

details as (
    select doc -> 'summary' ->> 'des' as des, doc
    from ({{ current_batch('sentry_details') }}) as batch
    where doc ? 'summary'
),

most_probable_impact as (
    select distinct on (details.des)
        details.des,
        {{ to_date("impact ->> 'date'") }} as impact_date
    from details
    cross join jsonb_array_elements(coalesce(details.doc -> 'data', '[]'::jsonb)) as impact
    where {{ to_float("impact ->> 'ip'") }} is not null
    order by details.des, {{ to_float("impact ->> 'ip'") }} desc, impact ->> 'date'
)

select
    objects.des,
    regexp_replace(trim(coalesce(objects.doc ->> 'fullname', objects.des)), '\s+', ' ', 'g') as fullname,
    {{ to_float("details.doc -> 'summary' ->> 'diameter'") }} * 1000 as diameter_m,
    {{ to_float("details.doc -> 'summary' ->> 'mass'") }} as mass_kg,
    {{ to_float("details.doc -> 'summary' ->> 'v_imp'") }} as entry_speed_kms,  -- v_imp, never v_inf
    {{ to_float("details.doc -> 'summary' ->> 'energy'") }} as energy_mt,
    {{ to_float("objects.doc ->> 'ip'") }} as impact_probability,
    most_probable_impact.impact_date,
    {{ to_int("objects.doc ->> 'n_imp'") }} as n_impacts,
    {{ to_date("objects.doc ->> 'last_obs'") }} as last_obs
from objects
join details on details.des = objects.des
join most_probable_impact on most_probable_impact.des = objects.des
where {{ to_float("details.doc -> 'summary' ->> 'diameter'") }} is not null
  and {{ to_float("details.doc -> 'summary' ->> 'mass'") }} is not null
  and {{ to_float("details.doc -> 'summary' ->> 'v_imp'") }} is not null
  and most_probable_impact.impact_date is not null
