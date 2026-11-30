"""Check that the gold business views match the notebook queries on PostgreSQL/dbt."""

import pytest
from decimal import Decimal

from dbt_helpers import build_models

MODELS = ('player_accuracy', 'damage_estimation_errors', 'asteroid_overestimation',
          'event_consequences', 'perfect_players')


@pytest.fixture
def metrics(conn, tmp_path):
    with conn.cursor() as cur:
        cur.execute('''DROP SCHEMA IF EXISTS gold CASCADE; CREATE SCHEMA gold;
            CREATE TABLE gold.dim_player(player_key bigint, player_id text, level text);
            CREATE TABLE gold.dim_location(location_key bigint, country text);
            CREATE TABLE gold.fact_event_toll(event_key bigint, location_key bigint, deaths int, damage_usd bigint);
            CREATE TABLE gold.fact_round(round_id text, player_key bigint, asteroid_event_key bigint,
                disaster_event_key bigint, location_key bigint, chose_asteroid_deaths boolean,
                correct_deaths boolean, chose_asteroid_damage boolean, correct_damage boolean,
                response_time_s double precision);
            INSERT INTO gold.dim_player VALUES
                (1,'p1','beginner'),(2,'p1','expert'),(3,'p2','intermediate'),
                (4,'p2','intermediate'),(5,'p3','expert');
            INSERT INTO gold.dim_location VALUES (10,'France'),(11,'United States'),(20,'France');
            INSERT INTO gold.fact_event_toll VALUES
                (1,10,100,300000000),(1,11,0,200000000),(2,20,200,100000000);
            INSERT INTO gold.fact_round VALUES
                ('r1',1,1,2,10,true,false,true,false,1),
                ('r2',2,1,2,11,false,true,true,false,3),
                ('r3',3,1,2,10,false,true,true,true,2),
                ('r4',4,1,2,10,false,true,NULL,NULL,4),
                ('r5',5,1,2,10,false,true,NULL,NULL,7);
            CREATE VIEW gold.v_q3_top_asteroids AS SELECT 1 AS old_score;
            CREATE VIEW gold.v_q4_top_cities AS SELECT 1 AS old_score;''')
    conn.commit()
    build_models(tmp_path, *MODELS)
    return conn


def rows(conn, view):
    with conn.cursor() as cur:
        cur.execute(f'SELECT * FROM gold.{view}')
        columns = [column[0] for column in cur.description]
        return [
            dict(zip(columns, [float(value) if isinstance(value, Decimal) else value for value in result]))
            for result in cur.fetchall()
        ]


def row(conn, view):
    results = rows(conn, view)
    assert len(results) == 1
    return results[0]


def test_notebook_queries(metrics):
    assert row(metrics, 'player_accuracy') == {'overall_accuracy': .6}
    assert row(metrics, 'damage_estimation_errors') == {'large_error_proportion': .5}
    assert row(metrics, 'event_consequences') == {'avg_damage_usd': 200000000.0}

    with metrics.cursor() as cur:
        cur.execute("SELECT to_regclass('gold.v_q3_top_asteroids'), to_regclass('gold.v_q4_top_cities')")
        assert cur.fetchone() == (None, None)
        cur.execute('SELECT level, mean_response_time FROM gold.asteroid_overestimation ORDER BY level')
        assert cur.fetchall() == [
            ('beginner', Decimal('1.00')),
            ('expert', Decimal('5.00')),
            ('intermediate', Decimal('3.00')),
        ]
        cur.execute('SELECT player_id FROM gold.perfect_players ORDER BY player_id')
        assert cur.fetchall() == [('p2',), ('p3',)]


def test_empty_rounds_and_repeat_build(metrics, tmp_path):
    with metrics.cursor() as cur:
        cur.execute('TRUNCATE gold.fact_round')
    metrics.commit()
    build_models(tmp_path, *MODELS)
    assert row(metrics, 'player_accuracy')['overall_accuracy'] is None
    assert row(metrics, 'damage_estimation_errors')['large_error_proportion'] is None
    assert rows(metrics, 'asteroid_overestimation') == []
    assert rows(metrics, 'perfect_players') == []

    with metrics.cursor() as cur:
        cur.execute("SELECT avg_damage_usd FROM gold.event_consequences")
        assert cur.fetchone() == (Decimal('200000000'),)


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
