"""Run selected real dbt models against the explicitly configured disposable warehouse."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def build_models(tmp_path, *models):
    executable = os.environ.get('DBT_TEST_EXECUTABLE') or shutil.which('dbt')
    if not executable:
        candidate = ROOT / '.venv' / 'dbt' / 'Scripts' / 'dbt.exe'
        executable = str(candidate) if candidate.exists() else None
    if not executable:
        pytest.skip('Set DBT_TEST_EXECUTABLE to the dbt binary')
    from psycopg.conninfo import conninfo_to_dict

    parameters = conninfo_to_dict(os.environ['WAREHOUSE_TEST_DSN'])
    env = {**os.environ, 'DBT_HOST': parameters.get('host', 'localhost'),
           'DBT_PORT': parameters.get('port', '5432'), 'DBT_USER': parameters.get('user', ''),
           'DBT_PASSWORD': parameters.get('password', ''), 'DBT_DBNAME': parameters['dbname'],
           'DBT_PROFILES_DIR': str(ROOT / 'dbt'), 'DBT_SEND_ANONYMOUS_USAGE_STATS': 'false'}
    result = subprocess.run([executable, '--no-use-colors', 'build', '--select', *models,
                             '--indirect-selection', 'cautious', '--project-dir', str(ROOT / 'dbt'),
                             '--target-path', str(tmp_path / 'target'), '--log-path', str(tmp_path / 'logs')],
                            env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
