"""The game's record of the rounds played: one MongoDB document per round, in raw.played_rounds.

The load_played_rounds DAG brings them into the warehouse (bronze, then fact_round and dim_player). The fields
are those of the synthetic rounds of generate_rounds. The game logs in as game_writer, which may only read and
insert in this collection.
"""

import os
import uuid
from datetime import UTC, date, datetime, time

from pymongo import MongoClient
from pymongo.collection import Collection

from duel import ASTEROID, player_level

COLLECTION = "played_rounds"
# A player is identified by their name: the same name on another day continues the same history.
PLAYER_NAMESPACE = uuid.UUID("5f0c3d2e-9b8a-4c1f-a6e7-2d4b8c9e0f13")


def connect() -> Collection:
    client = MongoClient(host=os.environ["GAME_MONGO_HOST"], username="game_writer",
                         password=os.environ["GAME_WRITER_PASSWORD"], authSource="raw",
                         serverSelectionTimeoutMS=3000, tz_aware=True)
    return client["raw"][COLLECTION]


def player_id(name: str) -> str:
    return str(uuid.uuid5(PLAYER_NAMESPACE, name.strip().casefold()))


def signup_date(rounds: Collection, player: str) -> date:
    """The date of the player's first round, or today for a new player."""
    first = rounds.find_one({"player_id": player}, {"player_signup_date": 1}, sort=[("played_at", 1)])
    return date.fromisoformat(first["player_signup_date"]) if first else datetime.now(UTC).date()


def current_level(rounds: Collection, player: str, now: datetime) -> str:
    """Level from the rounds played on earlier days, as for the synthetic players."""
    start_of_day = datetime.combine(now.date(), time.min, tzinfo=UTC)
    return player_level(rounds.count_documents({"player_id": player, "played_at": {"$lt": start_of_day}}))


def record(rounds: Collection, player: dict, duel, deaths_pick: str, damage_pick: str | None,
           response_time_s: float) -> None:
    now = datetime.now(UTC)
    asks_damage = duel.asks_damage
    rounds.insert_one({
        "round_id": str(uuid.uuid4()),
        "player_id": player["player_id"],
        "player_country": player["country"],
        "player_level": current_level(rounds, player["player_id"], now),
        "player_signup_date": player["signup_date"].isoformat(),
        "played_at": now,
        "asteroid_des": duel.asteroid["des"],
        "geonameid": duel.asteroid["geonameid"],
        "dis_no": duel.disaster["dis_no"],
        "chose_asteroid_deaths": deaths_pick == ASTEROID,
        "correct_deaths": duel.is_right("deaths", deaths_pick),
        "chose_asteroid_damage": damage_pick == ASTEROID if asks_damage else None,
        "correct_damage": duel.is_right("damage_usd", damage_pick) if asks_damage else None,
        "response_time_s": round(response_time_s, 1),
    })
