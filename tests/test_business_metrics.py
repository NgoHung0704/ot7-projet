"""Check the revised brief on actual PostgreSQL/dbt, including missing answers and player history."""

import pytest
from decimal import Decimal

from dbt_helpers import build_models

MODELS = ('player_accuracy', 'damage_estimation_errors', 'asteroid_overestimation',
          'event_consequences', 'perfect_players')


@pytest.fixture
def metrics(conn, tmp_path):
    with conn.cursor() as cur:
        cur.execute('''DROP SCHEMA IF EXISTS gold CASCADE; CREATE SCHEMA gold;
            CREATE TABLE gold.dim_event(event_key bigint, event_id text, event_name text, origin text, is_current boolean);
            CREATE TABLE gold.dim_player(player_key bigint, player_id text);
            CREATE TABLE gold.fact_event_toll(event_key bigint, location_key bigint, deaths int, damage_usd bigint);
            CREATE TABLE gold.fact_round(round_id text, player_key bigint, asteroid_event_key bigint,
                disaster_event_key bigint, location_key bigint, chose_asteroid_deaths boolean,
                correct_deaths boolean, chose_asteroid_damage boolean, correct_damage boolean);
            INSERT INTO gold.dim_event VALUES (1,'a','Asteroid','Simulated',true),
                (2,'h','Disaster','Historical',true),(3,'old','Old asteroid','Simulated',false);
            INSERT INTO gold.dim_player VALUES (1,'p1'),(2,'p1'),(3,'p2'),(4,'p3');
            INSERT INTO gold.fact_event_toll VALUES (1,10,100,30000000),(1,11,0,20000000),
                (2,20,200,10000000),(3,10,999,999999999);
            INSERT INTO gold.fact_round VALUES
                ('r1',1,1,2,10,true,false,false,false),
                ('r2',2,1,2,11,false,true,true,false),
                ('r3',3,1,2,10,false,true,true,true),
                ('r4',3,1,2,10,false,true,NULL,NULL),
                ('r5',4,1,2,10,false,true,NULL,NULL);
            CREATE VIEW gold.v_q3_top_asteroids AS SELECT 1 AS old_score;
            CREATE VIEW gold.v_q4_top_cities AS SELECT 1 AS old_score;''')
    conn.commit()
    build_models(tmp_path, *MODELS)
    return conn


def row(conn, view):
    with conn.cursor() as cur:
        cur.execute(f'SELECT * FROM gold.{view}')
        return dict(zip([column[0] for column in cur.description],
                        [float(value) if isinstance(value, Decimal) else value for value in cur.fetchone()]))


def test_revised_metrics(metrics):
    accuracy = row(metrics, 'player_accuracy')
    assert accuracy['death_answers'] == 5
    assert accuracy['damage_answers'] == 3
    assert accuracy['death_accuracy'] == pytest.approx(.8)
    assert accuracy['damage_accuracy'] == pytest.approx(1/3)
    assert accuracy['overall_answer_accuracy'] == pytest.approx(5/8)
    errors = row(metrics, 'damage_estimation_errors')
    assert errors['wrong_damage_answers'] == 2
    assert errors['large_error_answers'] == 1
    assert errors['large_error_share_of_wrong_answers'] == pytest.approx(.5)
    overestimate = row(metrics, 'asteroid_overestimation')
    assert overestimate['overestimated_death_answers'] == 1
    assert overestimate['overestimation_death_rate'] == pytest.approx(.2)
    with metrics.cursor() as cur:
        cur.execute("SELECT to_regclass('gold.v_q3_top_asteroids'), to_regclass('gold.v_q4_top_cities')")
        assert cur.fetchone() == (None, None)
        cur.execute('SELECT event_id, avg_deaths, avg_damage_usd FROM gold.event_consequences ORDER BY event_key')
        assert cur.fetchall() == [('a', 50, 25000000), ('h', 200, 10000000)]
        cur.execute('SELECT player_id FROM gold.perfect_players ORDER BY player_id')
        assert cur.fetchall() == [('p2',)]


def test_empty_unknown_and_repeat_build(metrics, tmp_path):
    with metrics.cursor() as cur:
        cur.execute('TRUNCATE gold.fact_round')
    metrics.commit()
    build_models(tmp_path, *MODELS)
    assert row(metrics, 'player_accuracy')['death_accuracy'] is None
    assert row(metrics, 'damage_estimation_errors')['large_error_share_of_wrong_answers'] is None
    assert row(metrics, 'asteroid_overestimation')['overestimation_death_rate'] is None
    with metrics.cursor() as cur:
        cur.execute("INSERT INTO gold.fact_round VALUES ('unknown',1,99,98,10,true,false,true,false)")
    metrics.commit()
    errors = row(metrics, 'damage_estimation_errors')
    assert errors['unverifiable_wrong_answers'] == 1
    assert errors['large_error_answers'] == 0
    assert errors['large_error_share_of_wrong_answers'] is None

    with metrics.cursor() as cur:
        cur.execute('UPDATE gold.fact_event_toll SET damage_usd=0 WHERE event_key=1 AND location_key=10')
        cur.execute('UPDATE gold.fact_event_toll SET damage_usd=30000000 WHERE event_key=2')
        cur.execute("INSERT INTO gold.fact_round VALUES ('negative_gap',3,1,2,10,false,true,true,false)")
    metrics.commit()
    assert row(metrics, 'damage_estimation_errors')['large_error_answers'] == 1


def test_partial_build_keeps_legacy_views(metrics, tmp_path):
    with metrics.cursor() as cur:
        cur.execute('CREATE VIEW gold.v_q3_top_asteroids AS SELECT 1; CREATE VIEW gold.v_q4_top_cities AS SELECT 1')
    metrics.commit()
    build_models(tmp_path, 'player_accuracy')
    with metrics.cursor() as cur:
        cur.execute('SELECT * FROM gold.v_q3_top_asteroids')
        assert cur.fetchone() == (1,)
        cur.execute('SELECT * FROM gold.v_q4_top_cities')
        assert cur.fetchone() == (1,)


def test_failed_build_keeps_legacy_views(metrics, tmp_path):
    with metrics.cursor() as cur:
        cur.execute('CREATE VIEW gold.v_q3_top_asteroids AS SELECT 1; CREATE VIEW gold.v_q4_top_cities AS SELECT 1')
        cur.execute('ALTER TABLE gold.fact_round RENAME COLUMN correct_damage TO missing_damage')
    metrics.commit()
    with pytest.raises(AssertionError):
        build_models(tmp_path, *MODELS)
    with metrics.cursor() as cur:
        cur.execute('SELECT * FROM gold.v_q3_top_asteroids')
        assert cur.fetchone() == (1,)
        cur.execute('SELECT * FROM gold.v_q4_top_cities')
        assert cur.fetchone() == (1,)
