-- Retire only our superseded views, only after all replacement models succeed; never cascade to other objects.
{% macro retire_legacy_risk_views(results) %}
    {% set completed = [] %}
    {% set failures = [] %}
    {% set replacements = ['player_accuracy', 'damage_estimation_errors', 'asteroid_overestimation',
                            'event_consequences', 'perfect_players'] %}
    {% if execute %}
        {% for result in results %}
            {% if result.status in ['error', 'fail', 'skipped'] %}
                {% do failures.append(result.node.name) %}
            {% endif %}
            {% if result.status == 'success' and result.node.name in replacements %}
                {% do completed.append(result.node.name) %}
            {% endif %}
        {% endfor %}
    {% endif %}
    {% if completed | length == replacements | length and failures | length == 0 %}
        DROP VIEW IF EXISTS gold.v_q3_top_asteroids;
        DROP VIEW IF EXISTS gold.v_q4_top_cities;
    {% else %}
        SELECT 1;
    {% endif %}
{% endmacro %}
