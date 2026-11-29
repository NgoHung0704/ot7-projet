"""Exercise the actual dbt views in disposable PostgreSQL, independently checking risk scores with pandas."""

import os
from pathlib import Path
import shutil
import subprocess

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DSN = os.environ.get("WAREHOUSE_TEST_DSN")


def build_views(tmp_path):
    executable = os.environ.get("DBT_TEST_EXECUTABLE") or shutil.which("dbt")
    if not executable:
        candidate = ROOT / ".venv" / "dbt" / "Scripts" / "dbt.exe"
        executable = str(candidate) if candidate.exists() else None
    if not executable:
        pytest.skip("DBT_TEST_EXECUTABLE must point to dbt 1.11 (see README)")
    from psycopg.conninfo import conninfo_to_dict

    parameters = conninfo_to_dict(DSN)
    env = {**os.environ, "DBT_HOST": parameters.get("host", "localhost"),
           "DBT_PORT": parameters.get("port", "5432"), "DBT_USER": parameters.get("user", ""),
           "DBT_PASSWORD": parameters.get("password", ""), "DBT_DBNAME": parameters["dbname"],
           "DBT_PROFILES_DIR": str(ROOT / "dbt"), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run([executable, "--no-use-colors", "build", "--select",
                             "v_q3_top_asteroids", "v_q4_top_cities", "--indirect-selection", "cautious",
                             "--project-dir", str(ROOT / "dbt"), "--target-path", str(tmp_path / "target"),
                             "--log-path", str(tmp_path / "logs")],
                            env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def ranked(conn, tmp_path):
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS gold CASCADE; CREATE SCHEMA gold")
        cur.execute("""CREATE TABLE gold.dim_event (
            event_key BIGINT PRIMARY KEY, event_id TEXT, event_name TEXT, diameter_m DOUBLE PRECISION,
            impact_probability DOUBLE PRECISION, origin TEXT, is_current BOOLEAN);
            CREATE TABLE gold.dim_location (location_key BIGINT PRIMARY KEY, city TEXT, country TEXT);
            CREATE TABLE gold.fact_event_toll (event_key BIGINT, location_key BIGINT, deaths INTEGER)""")
        cur.executemany("INSERT INTO gold.dim_event VALUES (%s,%s,%s,%s,%s,%s,%s)", [
            (1, "a", "Asteroid A", 140, .1, "Simulated", True),
            (2, "b", "Asteroid B", 1000, .01, "Simulated", True),
            (3, "zero", "Zero probability", 20, 0., "Simulated", True),
            (4, "unknown", "Unknown probability", 20, None, "Simulated", True),
            (5, "a", "Old version of A", 140, 1., "Simulated", False),
            (6, "historical", "Earthquake", None, 1., "Historical", True),
            *[(key, f"filler-{key}", "Filler", 20, .001, "Simulated", True) for key in range(7, 18)]])
        cur.executemany("INSERT INTO gold.dim_location VALUES (%s,%s,%s)",
                        [(key, "Same city name", f"Country {key}") for key in range(1, 13)])
        cur.executemany("INSERT INTO gold.fact_event_toll VALUES (%s,%s,%s)", [
            *[(1, city, city * 10) for city in range(1, 13)],
            (2, 1, 1000), (2, 2, 3000), (3, 1, 100000), (4, 1, 100000),
            (2, 3, 3001), (2, 4, None), (5, 1, 10000000), (6, 1, 10000000),
            *[(key, 1, 10) for key in range(7, 18)]])
    conn.commit()
    build_views(tmp_path)
    return conn


def frame(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[column[0] for column in cur.description])


def test_q3_matches_independent_pandas_average_and_top_ten(ranked):
    source = frame(ranked, """SELECT e.event_key, e.event_id, e.impact_probability, f.deaths
        FROM gold.dim_event e JOIN gold.fact_event_toll f USING (event_key)
        WHERE e.origin='Simulated' AND e.is_current""")
    expected = source.groupby(["event_key", "event_id"], as_index=False).agg(
        impact_probability=("impact_probability", "first"), avg_deaths=("deaths", "mean"))
    expected["risk_weighted_deaths"] = expected.impact_probability * expected.avg_deaths
    expected = expected.sort_values(["risk_weighted_deaths", "event_id", "event_key"],
                                    ascending=[False, True, True], na_position="last").head(10)
    actual = frame(ranked, """SELECT event_key, avg_deaths, risk_weighted_deaths
        FROM gold.v_q3_top_asteroids ORDER BY risk_weighted_deaths DESC NULLS LAST, event_id, event_key""")
    assert actual.event_key.tolist() == expected.event_key.tolist()
    assert actual.iloc[0].risk_weighted_deaths == pytest.approx(expected.risk_weighted_deaths.max())
    assert actual.iloc[0].event_key == 2
    assert actual.avg_deaths.astype(float).tolist() == pytest.approx(expected.avg_deaths.tolist())
    assert actual.risk_weighted_deaths.tolist() == pytest.approx(expected.risk_weighted_deaths.tolist())
    with ranked.cursor() as cur:
        cur.execute("DELETE FROM gold.fact_event_toll WHERE event_key >= 7")
    remaining = frame(ranked, """SELECT event_id, risk_weighted_deaths FROM gold.v_q3_top_asteroids
        ORDER BY risk_weighted_deaths DESC NULLS LAST, event_id, event_key""")
    assert remaining.event_id.tolist() == ["b", "a", "zero", "unknown"]
    assert remaining.risk_weighted_deaths.iloc[2] == 0
    assert pd.isna(remaining.risk_weighted_deaths.iloc[3])


def test_q4_is_top_ten_per_asteroid_and_preserves_unknown_probability(ranked):
    actual = frame(ranked, "SELECT * FROM gold.v_q4_top_cities ORDER BY event_key, city_rank")
    assert set(actual.event_key) == {1, 2, 3, 4, *range(7, 18)}
    first = actual[actual.event_id == "a"]
    assert first.location_key.tolist() == list(range(12, 2, -1))
    assert first.deaths.tolist() == list(range(120, 20, -10))
    assert first.risk_weighted_deaths.tolist() == pytest.approx(list(range(12, 2, -1)))
    assert len(first.city.unique()) == 1
    assert len(first.country.unique()) == 10
    second = actual[actual.event_id == "b"]
    assert second.location_key.tolist() == [3, 2, 1, 4]
    assert second.risk_weighted_deaths.iloc[:3].tolist() == pytest.approx([30.01, 30, 10])
    assert pd.isna(second.risk_weighted_deaths.iloc[3])
    assert actual[actual.event_id == "zero"].risk_weighted_deaths.iloc[0] == 0
    assert pd.isna(actual[actual.event_id == "unknown"].risk_weighted_deaths.iloc[0])


def test_rerun_uses_latest_probability_and_remains_views(ranked, tmp_path):
    with ranked.cursor() as cur:
        cur.execute("UPDATE gold.dim_event SET impact_probability=1 WHERE event_key=1")
    ranked.commit()
    build_views(tmp_path)
    actual = frame(ranked, "SELECT * FROM gold.v_q3_top_asteroids ORDER BY risk_weighted_deaths DESC NULLS LAST")
    assert actual.iloc[0].event_key == 1
    assert actual.iloc[0].risk_weighted_deaths == 65
    assert len(actual) == 10
    with ranked.cursor() as cur:
        cur.execute("SELECT relkind FROM pg_class WHERE oid IN ('gold.v_q3_top_asteroids'::regclass, 'gold.v_q4_top_cities'::regclass)")
        assert cur.fetchall() == [("v",), ("v",)]


def test_views_allow_an_empty_warehouse(ranked):
    with ranked.cursor() as cur:
        cur.execute("TRUNCATE gold.fact_event_toll")
        cur.execute("SELECT count(*) FROM gold.v_q3_top_asteroids")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM gold.v_q4_top_cities")
        assert cur.fetchone()[0] == 0
