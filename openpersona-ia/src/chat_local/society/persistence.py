import json
from dataclasses import asdict
from pathlib import Path
import sqlite3

from chat_local.society.engine import (
    BUILDINGS, GOALS, JOBS, MAX_BUILDINGS, MAX_LOG, MAX_MONEY, MAX_RESIDENTS, MAX_STATS, PERSONAL_EVENTS,
    POLICIES, PRODUCTS,
    TECHNOLOGIES, TRAITS, Building, Proposal, Resident, Settings, Society, money, on_grid, road,
)


VERSION = 1
MAX_FILE = 2 * 1024**2
COUNTERS = ("tick", "random_index", "next_resident", "next_building", "next_proposal",
            "treasury", "tax", "approval", "mayor", "term_until", "research", "food_produced", "outage_until")
ACTIVITIES = ("idle", "rest", "eat", "work", "buy", "buy_goods", "use_goods", "sell", "study", "heal",
              "visit", "talk", "help", "job", "open", "propose", "vote_yes", "vote_no")


def encode(world):
    return json.dumps({
        "version": VERSION, "settings": asdict(world.settings),
        **{name: getattr(world, name) for name in COUNTERS},
        "residents": [asdict(resident) for resident in world.residents.values()],
        "buildings": [asdict(building) for building in world.buildings.values()],
        "proposals": [asdict(proposal) for proposal in world.proposals.values()],
        "technology": world.technology, "log": world.log, "stats": world.stats,
        "prices": world.prices, "demand": world.demand,
    }, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def require(condition):
    if not condition:
        raise ValueError("invalid society")


def integer(value, low=0, high=100_000_000):
    return type(value) is int and low <= value <= high


def read_records(data, key, cls, limit):
    entries = data[key]
    require(isinstance(entries, list) and len(entries) <= limit)
    records = {}
    for entry in entries:
        row = cls(**entry)
        require(integer(row.id, 1) and row.id not in records)
        records[row.id] = row
    return records


def resources(source):
    require(isinstance(source, dict) and source.keys() == set(PRODUCTS))
    require(all(integer(amount) for amount in source.values()))
    return source


def events(log, limit):
    require(isinstance(log, list) and len(log) <= limit)
    for row in log:
        require(isinstance(row, list) and 1 <= len(row) <= 6 and all(
            (isinstance(item, str) and len(item) <= 150) or integer(item) for item in row
        ))
    return log


def decode(payload):
    try:
        require(len(payload) <= MAX_FILE)
        data = json.loads(payload)
        require(isinstance(data, dict) and type(data.get("version")) is int and data["version"] == VERSION)
        settings = Settings(**data["settings"])
        world = Society(settings)
        for name in COUNTERS:
            value = data[name]
            require(integer(value))
            setattr(world, name, value)
        require(world.tax <= 35 and world.approval <= 100 and world.research <= 5000 and money(world.treasury))
        world.residents = read_records(data, "residents", Resident, MAX_RESIDENTS)
        world.buildings = read_records(data, "buildings", Building, MAX_BUILDINGS)
        world.proposals = read_records(data, "proposals", Proposal, 4)
        require(world.mayor == 0 or world.mayor in world.residents)
        for counter, records in ((world.next_resident, world.residents), (world.next_building, world.buildings),
                                 (world.next_proposal, world.proposals)):
            require(counter > max(records, default=0))
        occupied = set()
        for building in world.buildings.values():
            require(building.kind in BUILDINGS and money(building.balance) and integer(building.condition, 0, 100))
            require(integer(building.x) and integer(building.y) and on_grid(building.x, building.y))
            tile = (building.x, building.y)
            require(tile not in occupied and not road(*tile) and world.near_road(*tile))
            require(integer(building.owner) and (building.owner == 0 or building.owner in world.residents))
            resources(building.stock)
            occupied.add(tile)
        require(any(building.kind == "hall" for building in world.buildings.values()))
        require(world.money_supply() <= MAX_MONEY)
        homes, jobs = {}, {}
        for person in world.residents.values():
            require(isinstance(person.name, str) and 0 < len(person.name.strip()) <= 55)
            require(isinstance(person.persona, str) and len(person.persona) <= 320)
            require(integer(person.age) and integer(person.avatar, 0, 7) and person.trait in TRAITS)
            require(integer(person.x) and integer(person.y) and on_grid(person.x, person.y) and money(person.balance))
            require(all(integer(getattr(person, key), 0, 100) for key in
                        ("hunger", "energy", "health", "happiness", "knowledge", "reputation")))
            require(integer(person.home) and integer(person.employer) and integer(person.target))
            require(integer(person.history_archived) and integer(person.unemployed_until))
            require(isinstance(person.memory_counts, dict) and person.memory_counts.keys() <= set(PERSONAL_EVENTS))
            require(all(integer(count, 1) for count in person.memory_counts.values()))
            require(sum(person.memory_counts.values()) == person.history_archived)
            require(person.activity in ACTIVITIES and (person.activity != "idle" or not person.route))
            resources(person.inventory)
            require(isinstance(person.goals, list) and len(person.goals) <= len(GOALS)
                    and all(goal in GOALS for goal in person.goals))
            events(person.history, 24)
            require(isinstance(person.relations, dict) and len(person.relations) <= MAX_RESIDENTS)
            for key, relation in person.relations.items():
                require(key.isascii() and key.isdigit() and int(key) in world.residents and int(key) != person.id)
                require(relation.keys() == {"affinity", "trust", "cooperation", "disputes"})
                require(all(integer(relation[field], -100 if field in ("affinity", "trust") else 0, 100)
                            for field in relation))
            require(isinstance(person.route, list) and len(person.route) <= 100)
            x, y = person.x, person.y
            for tile in person.route:
                require(isinstance(tile, list) and len(tile) == 2 and all(integer(coord) for coord in tile))
                require(on_grid(*tile) and abs(x - tile[0]) + abs(y - tile[1]) == 1)
                x, y = tile
            if person.home:
                home = world.buildings.get(person.home)
                require(home is not None and home.kind == "house")
                homes[home.id] = homes.get(home.id, 0) + 1
                require(homes[home.id] <= home.capacity)
            if person.employer:
                require(person.occupation in JOBS)
                employer = world.buildings[person.employer]
                key = (employer.id, person.occupation)
                jobs[key] = jobs.get(key, 0) + 1
                require((BUILDINGS[employer.kind][3] == person.occupation and jobs[key] <= employer.capacity)
                        or (employer.kind == "hall" and person.occupation == "builder" and jobs[key] == 1))
            else:
                require(person.occupation == "")
        for proposal in world.proposals.values():
            require(proposal.policy in POLICIES and integer(proposal.author) and integer(proposal.deadline))
            require(proposal.author == 0 or proposal.author in world.residents)
            require(isinstance(proposal.votes, dict) and len(proposal.votes) <= len(world.residents))
            require(all(key.isascii() and key.isdigit() and int(key) in world.residents and type(vote) is bool
                        for key, vote in proposal.votes.items()))
        world.technology = data["technology"]
        require(world.technology.keys() == set(TECHNOLOGIES))
        require(all(integer(level, 0, 3) for level in world.technology.values()))
        world.prices, world.demand = resources(data["prices"]), resources(data["demand"])
        require(1 <= world.prices["food"] <= 12 and 2 <= world.prices["goods"] <= 18)
        world.log = events(data["log"], MAX_LOG)
        world.stats = data["stats"]
        require(isinstance(world.stats, list) and len(world.stats) <= MAX_STATS)
        keys = {"day", "population", "happiness", "health", "education", "employment", "food",
                "cash", "treasury", "price", "goods_price", "technology"}
        for item in world.stats:
            require(item.keys() == keys and all(type(value) in (int, float) and 0 <= value <= MAX_MONEY
                                               for value in item.values()))
        return world
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise ValueError("invalid society") from exc


class SocietyStore:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS societies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                state TEXT NOT NULL,
                modified TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def list(self):
        return self.db.execute("SELECT id, name, modified FROM societies ORDER BY modified DESC, id DESC").fetchall()

    def save(self, world, entry=None):
        state = encode(world)
        require(len(state.encode("utf-8")) <= MAX_FILE)
        with self.db:
            if entry is not None:
                updated = self.db.execute("""UPDATE societies SET state=?, modified=CURRENT_TIMESTAMP WHERE id=?""",
                                          (state, entry))
                if updated.rowcount:
                    return entry
            return self.db.execute("INSERT INTO societies(name, state) VALUES (?, ?)",
                                   (world.settings.city, state)).lastrowid

    def load(self, entry):
        row = self.db.execute("SELECT state FROM societies WHERE id=?", (entry,)).fetchone()
        if row is None:
            raise ValueError("missing society")
        return decode(row[0])

    def rename(self, entry, name):
        name = name.strip()
        require(0 < len(name) <= 60)
        with self.db:
            self.db.execute("UPDATE societies SET name=? WHERE id=?", (name, entry))

    def delete(self, entry):
        with self.db:
            self.db.execute("DELETE FROM societies WHERE id=?", (entry,))

    def close(self):
        self.db.close()


def import_society(path):
    with Path(path).open("rb") as file:
        payload = file.read(MAX_FILE + 1)
    return decode(payload)
