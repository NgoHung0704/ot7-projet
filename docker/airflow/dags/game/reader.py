"""Create the read-only login role of the game app, before dbt builds the game views it is granted."""

from pathlib import Path

from db import transaction

ROLE_SQL = Path(__file__).with_name("reader_role.sql")


def ensure_reader_role(conn, reader_password: str) -> None:
    if not reader_password:
        raise ValueError("GAME_READER_PASSWORD is empty")
    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('game.reader_password', %s, true)", (reader_password,))
            cur.execute(ROLE_SQL.read_text(encoding="utf-8"))
