"""Run the dbt project from an Airflow task, with the credentials of Airflow's postgres_warehouse connection.

dbt lives in its own virtualenv in the Airflow image (its dependencies clash with Airflow's), and its project
is the repository's dbt/ folder, mounted at /opt/airflow/dbt.
"""

import logging
import os
import subprocess

from airflow.providers.postgres.hooks.postgres import PostgresHook

DBT = "/home/airflow/dbt-venv/bin/dbt"
PROJECT = "/opt/airflow/dbt"
# One dbt run at a time: runs share the tables they rebuild and the target folder. Created by airflow-init.
DBT_POOL = "dbt"

log = logging.getLogger(__name__)


def run_dbt(*args: str) -> None:
    connection = PostgresHook.get_connection("postgres_warehouse")
    env = {
        **os.environ,
        "DBT_HOST": connection.host,
        "DBT_PORT": str(connection.port or 5432),
        "DBT_USER": connection.login,
        "DBT_PASSWORD": connection.password,
        "DBT_DBNAME": connection.schema,
        "DBT_PROFILES_DIR": PROJECT,
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }
    # dbt's run artifacts and logs stay in the container, not in the mounted repository.
    # Tests follow the cautious indirect selection: with the eager default, a test spanning two layers (e.g. the
    # gold test on stg_round) would run in the silver build and fail on the gold tables that do not exist yet.
    command = [DBT, "--no-use-colors", *args, "--indirect-selection", "cautious", "--project-dir", PROJECT,
               "--target-path", "/tmp/dbt/target", "--log-path", "/tmp/dbt/logs"]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        log.info(line)
    if result.returncode:
        raise RuntimeError(f"dbt {' '.join(args)} failed:\n{result.stdout[-3000:]}{result.stderr[-2000:]}")
