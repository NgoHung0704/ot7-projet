"""Create the MongoDB user with which the game app records each round played into raw.played_rounds.

It may only read and insert in that collection: reading gives a player's earlier rounds (level, signup date).
"""

from pymongo.database import Database

from bronze.export import PLAYED_ROUNDS

ROLE = "played_rounds_writer"
USER = "game_writer"


def ensure_writer_user(db: Database, password: str) -> None:
    if not password:
        raise ValueError("GAME_WRITER_PASSWORD is empty")
    privileges = [{"resource": {"db": db.name, "collection": PLAYED_ROUNDS}, "actions": ["find", "insert"]}]
    if db.command("rolesInfo", ROLE)["roles"]:
        db.command("updateRole", ROLE, privileges=privileges, roles=[])
    else:
        db.command("createRole", ROLE, privileges=privileges, roles=[])
    if db.command("usersInfo", USER)["users"]:
        db.command("updateUser", USER, pwd=password, roles=[ROLE])
    else:
        db.command("createUser", USER, pwd=password, roles=[ROLE])
    db[PLAYED_ROUNDS].create_index("player_id")
