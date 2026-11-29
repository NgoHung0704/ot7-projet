-- A region name reduced to what GeoNames and GEM share: no accents, no case, no punctuation, and without the
-- generic words one of them adds ("State of Berlin" and "Berlin" both become "berlin").
{% macro normalize_region(name) -%}
    (select coalesce(string_agg(word, '' order by position), '')
     from regexp_split_to_table(lower(unaccent(coalesce({{ name }}, ''))), '[^a-z0-9]+')
          with ordinality as words (word, position)
     where word <> ''
       and word not in ('city', 'state', 'of', 'province', 'region', 'oblast', 'governorate', 'division', 'district',
                        'prefecture', 'municipality', 'capital', 'metropolitan', 'federal', 'the', 'special',
                        'administrative', 'ciudad', 'autonoma', 'de'))
{%- endmacro %}
