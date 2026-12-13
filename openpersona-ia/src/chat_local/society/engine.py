from collections import deque
from dataclasses import dataclass, field
from random import Random


WIDTH, HEIGHT = 23, 17
TICKS_PER_DAY = 12
MAX_RESIDENTS = 40
MAX_BUILDINGS = 90
MAX_LOG = 160
MAX_STATS = 180
MAX_MONEY = 10_000_000
ROAD_X, ROAD_Y = {4, 11, 18}, {4, 8, 12}
POPULATIONS = (5, 10, 15, 20)
MODES = ("observer", "mayor", "sandbox")
PROCESSING = {"economy": 36, "balanced": 16, "advanced": 8}
DIFFICULTIES = ("easy", "normal", "hard")
PRODUCTS = ("food", "goods")

# Build cost, capacity, daily maintenance, profession (where applicable).
BUILDINGS = {
    "house": (85, 4, 1, None),
    "farm": (145, 4, 2, "farmer"),
    "market": (150, 4, 2, "merchant"),
    "hospital": (220, 3, 3, "doctor"),
    "school": (170, 3, 2, "teacher"),
    "hall": (180, 5, 2, "administrator"),
    "park": (70, 6, 1, None),
    "library": (110, 6, 1, None),
    "factory": (235, 6, 3, "worker"),
    "lab": (250, 3, 3, "researcher"),
}
JOBS = (*dict.fromkeys(spec[3] for spec in BUILDINGS.values() if spec[3]), "builder")
PUBLIC = {"hospital", "school", "hall", "park", "library", "lab"}
TECHNOLOGIES = ("agriculture", "energy", "medicine", "education", "industry")
POLICIES = ("lower_tax", "raise_tax", "farm", "park", "hospital", "library")
TRAITS = ("curious", "cooperative", "practical", "quiet")
GOALS = ("learn", "save", "community", "care")
EVENTS = ("shortage", "growth", "unemployment", "festival", "discovery", "infrastructure",
          "donation", "arrival", "migration", "storm", "outage")
REASONS = ("needs", "work", "community", "learn", "stock", "vote")
PERSONAL_EVENTS = ("hired", "decision", "bought", "sold", "helped", "spoke", "completed")
NAMES = ("Ana", "Rui", "Emi", "Kai", "Lia", "Noa", "Mika", "Sol", "Nina", "Leo", "Yuki", "Ari",
         "Bia", "Hana", "Davi", "Ivo", "Ren", "Luna", "Eva", "Nuno", "Maya", "Yuri")


def clamp(value, lower=0, upper=100):
    return max(lower, min(upper, value))


def on_grid(x, y):
    return 0 <= x < WIDTH and 0 <= y < HEIGHT


def road(x, y):
    return x in ROAD_X or y in ROAD_Y


def money(value):
    return type(value) is int and 0 <= value <= MAX_MONEY


@dataclass
class Settings:
    city: str = "Aurora"
    population: int = 10
    initial_money: int = 1600
    model: str = ""
    difficulty: str = "normal"
    speed: int = 1
    decision_interval: int = 12
    mode: str = "observer"
    processing: str = "economy"
    seed: int = 42
    autosave_days: int = 3

    def validate(self):
        if not isinstance(self.city, str) or not self.city.strip() or len(self.city) > 60:
            raise ValueError("invalid city")
        if not isinstance(self.model, str) or len(self.model) > 150:
            raise ValueError("invalid model")
        if type(self.population) is not int or self.population not in POPULATIONS or not money(self.initial_money):
            raise ValueError("invalid starting resources")
        if self.mode not in MODES or self.processing not in PROCESSING or self.difficulty not in DIFFICULTIES:
            raise ValueError("invalid game settings")
        for value, low, high in ((self.seed, 0, 2**31 - 1), (self.decision_interval, 1, 120),
                                 (self.autosave_days, 0, 30)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid numerical setting")
        if type(self.speed) is not int or self.speed not in (1, 2, 4, 8):
            raise ValueError("invalid speed")


@dataclass
class Resident:
    id: int
    name: str
    age: int
    trait: str
    x: int
    y: int
    avatar: int = 0
    persona: str = ""
    occupation: str = ""
    employer: int = 0
    home: int = 0
    balance: int = 0
    inventory: dict = field(default_factory=lambda: {"food": 2, "goods": 0})
    hunger: int = 22
    energy: int = 85
    health: int = 88
    happiness: int = 65
    knowledge: int = 20
    reputation: int = 40
    goals: list = field(default_factory=list)
    relations: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    history_archived: int = 0
    memory_counts: dict = field(default_factory=dict)
    activity: str = "idle"
    target: int = 0
    route: list = field(default_factory=list)
    unemployed_until: int = 0

    def remember(self, code, *args):
        self.history.append([code, *args])
        if len(self.history) > 24:
            archived, *_ = self.history.pop(0)
            self.memory_counts[archived] = self.memory_counts.get(archived, 0) + 1
            self.history_archived += 1


@dataclass
class Building:
    id: int
    kind: str
    x: int
    y: int
    owner: int = 0
    balance: int = 0
    condition: int = 100
    stock: dict = field(default_factory=lambda: {"food": 0, "goods": 0})

    @property
    def capacity(self):
        return BUILDINGS[self.kind][1]


@dataclass
class Proposal:
    id: int
    policy: str
    author: int
    deadline: int
    votes: dict = field(default_factory=dict)


class Society:
    def __init__(self, settings: Settings):
        settings.validate()
        self.settings = settings
        self.tick = 0
        self.random_index = 0
        self.next_resident = self.next_building = self.next_proposal = 1
        self.treasury = settings.initial_money
        self.tax = {"easy": 8, "normal": 12, "hard": 17}[settings.difficulty]
        self.approval = 65
        self.mayor = 0
        self.term_until = 0
        self.residents = {}
        self.buildings = {}
        self.proposals = {}
        self.technology = dict.fromkeys(TECHNOLOGIES, 0)
        self.research = 0
        self.log = []
        self.stats = []
        self.prices = {"food": 3, "goods": 5}
        self.demand = {"food": 0, "goods": 0}
        self.food_produced = 0
        self.outage_until = 0
        self.service_visits = {}

    @classmethod
    def create(cls, settings: Settings, personas=()):
        city = cls(settings)
        sites = [(x, y) for y in range(1, HEIGHT - 1) for x in range(1, WIDTH - 1)
                 if not road(x, y) and city.near_road(x, y)]
        rng = city.rng()
        rng.shuffle(sites)
        kinds = ["house"] * ((settings.population + 3) // 4) + [kind for kind in BUILDINGS if kind != "house"]
        for kind, (x, y) in zip(kinds, sites):
            building = city.add_building(kind, x, y)
            if kind in ("farm", "market", "factory"):
                building.balance = min(city.treasury, settings.initial_money // 15)
                city.treasury -= building.balance
            if kind in ("farm", "market"):
                building.stock["food"] = settings.population * (3 if kind == "market" else 2)
            if kind in ("market", "factory"):
                building.stock["goods"] = settings.population
        initial_pay = min(city.treasury, settings.initial_money // 2) // settings.population
        for index in range(settings.population):
            city.add_resident(personas[index] if index < len(personas) else None, grant=initial_pay, announce=False)
        for resident in city.residents.values():
            jobs = city.available_jobs(resident)
            if jobs:
                city.hire(resident, jobs[0])
        city.election()
        city.record("founded", settings.city)
        city.record_stats()
        return city

    @property
    def day(self):
        return self.tick // TICKS_PER_DAY + 1

    @property
    def calendar(self):
        elapsed = self.day - 1
        return elapsed // 360 + 1, elapsed % 360 // 30 + 1, elapsed % 30 + 1, self.tick % TICKS_PER_DAY * 2

    def rng(self):
        self.random_index += 1
        return Random(f"{self.settings.seed}:{self.random_index}")

    def record(self, code, *args):
        self.log.append([self.tick, code, *args])
        if len(self.log) > MAX_LOG:
            del self.log[:-MAX_LOG]

    def add_building(self, kind, x, y, owner=0):
        building = Building(self.next_building, kind, x, y, owner)
        self.buildings[building.id] = building
        self.next_building += 1
        return building

    def near_road(self, x, y):
        return any(road(nx, ny) and on_grid(nx, ny)
                   for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))

    def building_site(self, x, y):
        return (type(x) is int and type(y) is int and on_grid(x, y) and not road(x, y)
                and self.near_road(x, y) and not any((b.x, b.y) == (x, y) for b in self.buildings.values()))

    def build(self, kind, x, y, owner=0, *, authority="player"):
        if authority == "player" and self.settings.mode == "observer":
            return False
        if (kind not in BUILDINGS or len(self.buildings) >= MAX_BUILDINGS or not self.building_site(x, y)
                or owner and owner not in self.residents):
            return False
        cost = BUILDINGS[kind][0]
        # Building spends funds into the local supply chain, never mints money.
        customer = self.residents.get(owner)
        if (customer.balance if customer else self.treasury) < cost:
            return False
        contractor = next((p for p in self.residents.values() if p.occupation == "builder" and p.id != owner), None)
        suppliers = [b for b in self.buildings.values() if b.kind == "factory"]
        if customer:
            customer.balance -= cost
        else:
            self.treasury -= cost
        wages = cost // 3 if contractor else 0
        if contractor:
            contractor.balance += wages
        if suppliers:
            suppliers[0].balance += cost - wages
        else:
            self.treasury += cost - wages
        self.add_building(kind, x, y, owner)
        if kind == "house":
            self.assign_homes()
        self.record("built", kind)
        return True

    def add_resident(self, persona=None, *, grant=18, announce=True):
        if len(self.residents) >= MAX_RESIDENTS:
            return None
        rng = self.rng()
        name, prompt = persona or ("", "")
        unique = self.next_resident
        name = name.strip()[:55] if isinstance(name, str) else ""
        if not name:
            name = NAMES[(unique - 1) % len(NAMES)]
            if unique > len(NAMES):
                name += f" {unique}"
        grant = min(self.treasury, grant)
        self.treasury -= grant
        resident = Resident(unique, name, rng.randint(19, 69), rng.choice(TRAITS),
                            11, 8, rng.randrange(8), str(prompt)[:320], balance=grant,
                            goals=list(rng.sample(GOALS, 2)))
        self.residents[unique] = resident
        self.next_resident += 1
        self.assign_homes()
        if resident.home:
            home = self.buildings[resident.home]
            resident.x, resident.y = home.x, home.y
        if announce:
            self.record("arrival", resident.name)
        return resident

    def assign_homes(self):
        homes = [b for b in self.buildings.values() if b.kind == "house" and b.condition > 15]
        occupancy = dict.fromkeys((b.id for b in homes), 0)
        for person in self.residents.values():
            if person.home not in occupancy or occupancy[person.home] >= self.buildings[person.home].capacity:
                person.home = 0
            if person.home:
                occupancy[person.home] += 1
        for person in self.residents.values():
            if person.home:
                continue
            for home in homes:
                if occupancy[home.id] < home.capacity:
                    person.home = home.id
                    occupancy[home.id] += 1
                    break

    def available_jobs(self, person):
        if self.tick < person.unemployed_until:
            return []
        employed = {}
        for resident in self.residents.values():
            if resident.id != person.id and resident.employer:
                key = (resident.employer, resident.occupation)
                employed[key] = employed.get(key, 0) + 1
        jobs = []
        for b in self.buildings.values():
            if b.condition <= 15:
                continue
            role = BUILDINGS[b.kind][3]
            if role and employed.get((b.id, role), 0) < b.capacity:
                jobs.append((b.id, role))
            if b.kind == "hall" and not employed.get((b.id, "builder")):
                jobs.append((b.id, "builder"))
        return sorted(jobs, key=lambda job: (employed.get(job, 0), job[1] == person.occupation, job[0]))

    def hire(self, person, job):
        if job not in self.available_jobs(person):
            return False
        person.employer, person.occupation = job
        person.remember("hired", person.occupation)
        return True

    def path(self, start, destination):
        # The grid is small. Prefer road neighbours and avoid entering unrelated buildings.
        start, destination = tuple(start), tuple(destination)
        blocked = {(b.x, b.y) for b in self.buildings.values()} - {start, destination}
        queue = deque([start])
        parents = {start: None}
        while queue and destination not in parents:
            x, y = queue.popleft()
            neighbors = ((x + 1, y), (x - 1, y), (x, y - 1), (x, y + 1))
            for tile in sorted(neighbors, key=lambda pos: not road(*pos)):
                if on_grid(*tile) and tile not in parents and tile not in blocked:
                    parents[tile] = (x, y)
                    queue.append(tile)
        route = []
        cursor = destination
        while cursor in parents and parents[cursor] is not None:
            route.append(list(cursor))
            cursor = parents[cursor]
        return route[::-1]

    def near_people(self, person):
        return sorted((other for other in self.residents.values() if other.id != person.id),
                      key=lambda other: (abs(person.x - other.x) + abs(person.y - other.y), other.id))

    def closest(self, person, predicate):
        matches = (b for b in self.buildings.values() if b.condition > 15 and predicate(b))
        return min(matches, key=lambda b: (abs(person.x - b.x) + abs(person.y - b.y), b.id), default=None)

    def legal_actions(self, person):
        actions = [("rest", person.home)]
        if person.inventory["food"]:
            actions.append(("eat", 0))
        market = self.closest(person, lambda b: b.kind == "market" and b.stock["food"] > 0)
        if market and person.balance >= self.prices["food"]:
            actions.append(("buy", market.id))
        if not market and person.balance >= self.prices["food"]:
            farm = self.closest(person, lambda b: b.kind == "farm" and b.stock["food"] > 0)
            if farm:
                actions.append(("buy", farm.id))
        goods = self.closest(person, lambda b: b.kind == "market" and b.stock["goods"] > 0)
        if goods and person.balance >= self.prices["goods"] and person.inventory["goods"] < 3:
            actions.append(("buy_goods", goods.id))
        if person.inventory["goods"]:
            actions.append(("use_goods", 0))
        can_work = person.employer in self.buildings and self.buildings[person.employer].condition > 15
        if can_work and person.energy >= 15:
            actions.append(("work", person.employer))
        market = self.closest(person, lambda b: b.kind == "market" and b.balance >= self.prices["goods"])
        if market and (person.inventory["goods"] or person.inventory["food"] > 2):
            actions.append(("sell", market.id))
        places = {
            "study": ("school", "library"), "visit": ("park", "market"),
            "heal": ("hospital",),
        }
        for action, kinds in places.items():
            place = self.closest(person, lambda b: b.kind in kinds)
            if place:
                actions.append((action, place.id))
        for other in self.near_people(person)[:2]:
            actions.append(("talk", other.id))
            if person.inventory["food"] > 1 and other.hunger >= 48:
                actions.append(("help", other.id))
        for job in self.available_jobs(person)[:4]:
            if job[0] != person.employer or job[1] != person.occupation:
                encoded = job[0] * len(JOBS) + JOBS.index(job[1])
                actions.append(("job", encoded))
        if not self.proposals and len(self.residents) >= 3:
            policy = 2 if sum(b.stock["food"] for b in self.buildings.values()) < len(self.residents) else 3
            actions.append(("propose", policy))
        for proposal in self.proposals.values():
            if str(person.id) not in proposal.votes:
                actions.extend((("vote_yes", proposal.id), ("vote_no", proposal.id)))
        if (person.balance >= BUILDINGS["market"][0] and len(self.buildings) < MAX_BUILDINGS
                and not any(b.kind == "market" and b.owner == person.id for b in self.buildings.values())):
            tile = self.find_site()
            if tile:
                actions.append(("open", tile[1] * WIDTH + tile[0]))
        return actions

    def automatic_action(self, person):
        choices = self.legal_actions(person)
        by_action = dict(choices)
        if person.hunger >= 40:
            for action in ("eat", "buy"):
                if action in by_action:
                    return action, by_action[action]
        if person.hunger >= 30 and not person.inventory["food"] and "buy" in by_action:
            return "buy", by_action["buy"]
        if person.health <= 48 and "heal" in by_action:
            return "heal", by_action["heal"]
        if person.energy < 32:
            return "rest", person.home
        if "vote_yes" in by_action:
            action = "vote_yes" if person.happiness >= 45 else "vote_no"
            return action, by_action[action]
        if not person.employer and "job" in by_action:
            return next(choice for choice in choices if choice[0] == "job")
        if person.inventory["goods"] >= 2 and "sell" in by_action:
            return "sell", by_action["sell"]
        preferences = ["work", "work", "work", "buy", "buy_goods", "use_goods", "talk", "visit", "rest"]
        if person.trait == "curious" or "learn" in person.goals:
            preferences.extend(("study", "study"))
        if person.trait == "cooperative" or "community" in person.goals:
            preferences.extend(("help", "propose", "talk"))
        if "save" in person.goals:
            preferences.extend(("work", "sell", "open"))
        if "care" in person.goals and person.health < 75:
            preferences.append("heal")
        action = self.rng().choice([choice for choice in preferences if choice in by_action])
        return action, by_action[action]

    def destination(self, person, action, target):
        if action in ("talk", "help"):
            other = self.residents[target]
            return other.x, other.y
        if action == "open":
            return target % WIDTH, target // WIDTH
        if action == "job":
            building = self.buildings[target // len(JOBS)]
        elif action in ("work", "buy", "buy_goods", "sell", "study", "visit", "heal", "rest"):
            building = self.buildings.get(target)
        else:
            building = None
        return (building.x, building.y) if building else (person.x, person.y)

    def plan(self, person, action, target, reason=""):
        if (type(target) is not int or not isinstance(action, str) or person.activity != "idle"
                or (action, target) not in self.legal_actions(person)):
            return False
        point = self.destination(person, action, target)
        person.route = self.path((person.x, person.y), point)
        if not person.route and (person.x, person.y) != point:
            return False
        person.activity, person.target = action, target
        if reason in REASONS:
            person.remember("decision", action, reason)
        return True

    def trade(self, person, building, product, *, buying):
        if building.kind not in ("market", "farm") or product not in PRODUCTS or building.condition <= 15:
            return False
        if building.kind == "farm" and (product != "food" or not buying):
            return False
        price = self.prices[product] if buying else max(1, self.prices[product] - 1)
        if buying:
            self.demand[product] += 1
            if person.balance < price or building.stock[product] < 1:
                return False
            person.balance -= price
            building.balance += price
            building.stock[product] -= 1
            person.inventory[product] += 1
        else:
            if building.balance < price or person.inventory[product] < 1:
                return False
            building.balance -= price
            person.balance += price
            building.stock[product] += 1
            person.inventory[product] -= 1
        person.remember("bought" if buying else "sold", product)
        return True

    def work(self, person, building):
        if person.employer != building.id or building.condition <= 15 or person.energy < 15:
            return False
        public = building.kind in PUBLIC
        wages = min(4 if person.occupation != "researcher" else 5, self.treasury if public else building.balance)
        tax = min(wages - 1, (wages * self.tax + 99) // 100) if wages else 0
        if public:
            self.treasury -= wages
        else:
            building.balance -= wages
        person.balance += wages - tax
        self.treasury += tax
        person.energy = clamp(person.energy - 7)
        person.reputation = clamp(person.reputation + 1)
        job = person.occupation
        if job == "farmer":
            produced = 3 + 2 * self.technology["agriculture"]
            building.stock["food"] += produced
            self.food_produced += produced
        elif job == "merchant":
            self.supply_market(building)
        elif job == "doctor":
            patients = sorted(self.residents.values(), key=lambda resident: (resident.health, resident.id))[:building.capacity]
            for patient in patients:
                patient.health = clamp(patient.health + 4 + self.technology["medicine"] * 2)
        elif job == "teacher":
            students = sorted(self.residents.values(), key=lambda resident: (resident.knowledge, resident.id))[:building.capacity]
            for student in students:
                student.knowledge = clamp(student.knowledge + 2 + self.technology["education"])
        elif job == "builder":
            damaged = min(self.buildings.values(), key=lambda item: item.condition)
            if damaged.condition < 100 and self.treasury > 0:
                if building.id != damaged.id:
                    damaged.balance += 1
                else:
                    building.balance += 1
                self.treasury -= 1
                damaged.condition = clamp(damaged.condition + 10)
        elif job == "worker" and self.tick >= self.outage_until:
            building.stock["goods"] += 2 + self.technology["industry"]
        elif job == "researcher":
            self.research = min(5000, self.research + 3 + person.knowledge // 20)
        elif job == "administrator":
            self.approval = clamp(self.approval + int(self.treasury > 60))
        return True

    def supply_market(self, market):
        for product, kind in (("food", "farm"), ("goods", "factory")):
            if market.stock[product] >= max(3, len(self.residents)):
                continue
            supplier = next((b for b in self.buildings.values() if b.kind == kind
                             and b.stock[product] > 0 and b.condition > 15), None)
            if supplier is None:
                continue
            unit = max(1, self.prices[product] - 1)
            quantity = min(6, supplier.stock[product], market.balance // unit)
            market.balance -= quantity * unit
            supplier.balance += quantity * unit
            supplier.stock[product] -= quantity
            market.stock[product] += quantity

    def interact(self, person, other, helping=False):
        if helping and (person.inventory["food"] < 1 or other.hunger < 40):
            return False
        if helping:
            person.inventory["food"] -= 1
            other.inventory["food"] += 1
            disposition, trust = 5, 4
        else:
            disagreement = person.trait != other.trait and self.rng().randrange(5) == 0
            disposition, trust = (-3, -2) if disagreement else (2, 1)
        for left, right in ((person, other), (other, person)):
            relation = left.relations.setdefault(str(right.id), {"affinity": 0, "trust": 0, "cooperation": 0, "disputes": 0})
            relation["affinity"] = clamp(relation["affinity"] + disposition, -100, 100)
            relation["trust"] = clamp(relation["trust"] + trust, -100, 100)
            relation["cooperation"] = clamp(relation["cooperation"] + int(helping))
            relation["disputes"] = clamp(relation["disputes"] + int(disposition < 0))
            left.happiness = clamp(left.happiness + (3 if helping else disposition))
            left.remember("helped" if helping else "spoke", right.name)
        if helping:
            person.reputation = clamp(person.reputation + 3)
        return True

    def execute(self, person, action, target):
        building = self.buildings.get(target)
        if action in ("study", "heal", "visit") and building:
            count = self.service_visits.get(building.id, 0)
            if count >= building.capacity:
                return False
            self.service_visits[building.id] = count + 1
        if action == "rest":
            person.energy = clamp(person.energy + (35 if person.home else 20))
        elif action == "eat" and person.inventory["food"]:
            person.inventory["food"] -= 1
            person.hunger = clamp(person.hunger - 52)
        elif action == "work" and building:
            return self.work(person, building)
        elif action == "buy" and building:
            return self.trade(person, building, "food", buying=True)
        elif action == "buy_goods" and building:
            return self.trade(person, building, "goods", buying=True)
        elif action == "use_goods" and person.inventory["goods"]:
            person.inventory["goods"] -= 1
            person.happiness = clamp(person.happiness + 8)
        elif action == "sell" and building:
            product = "goods" if person.inventory["goods"] else "food"
            if product == "food" and person.inventory["food"] <= 2:
                return False
            return self.trade(person, building, product, buying=False)
        elif action in ("talk", "help") and target in self.residents and target != person.id:
            other = self.residents[target]
            if abs(person.x - other.x) + abs(person.y - other.y) <= 2:
                return self.interact(person, other, helping=action == "help")
            return False
        elif action == "study" and building and building.kind in ("school", "library") and building.condition > 15:
            person.knowledge = clamp(person.knowledge + 5 + self.technology["education"] * 2)
        elif action == "heal" and building and building.kind == "hospital" and building.condition > 15:
            person.health = clamp(person.health + 8 + self.technology["medicine"] * 3)
        elif action == "visit" and building and building.kind in ("park", "market") and building.condition > 15:
            person.happiness = clamp(person.happiness + 6)
        elif action == "job":
            return self.hire(person, (target // len(JOBS), JOBS[target % len(JOBS)]))
        elif action == "open":
            return self.build("market", target % WIDTH, target // WIDTH, person.id, authority="resident")
        elif action == "propose" and 0 <= target < len(POLICIES):
            return self.propose(POLICIES[target], person.id)
        elif action in ("vote_yes", "vote_no"):
            return self.vote(person.id, target, action == "vote_yes")
        else:
            return False
        person.remember("completed", action)
        return True

    def find_site(self):
        occupied = {(b.x, b.y) for b in self.buildings.values()}
        return next(((x, y) for y in range(1, HEIGHT - 1) for x in range(1, WIDTH - 1)
                     if (x, y) not in occupied and not road(x, y) and self.near_road(x, y)), None)

    def propose(self, policy, author=0):
        if (policy not in POLICIES or len(self.proposals) >= 4
                or any(proposal.policy == policy for proposal in self.proposals.values())
                or author not in self.residents and (author != 0 or self.settings.mode == "observer")):
            return False
        proposal = Proposal(self.next_proposal, policy, author, self.day + 2)
        self.proposals[proposal.id] = proposal
        self.next_proposal += 1
        self.record("proposal", policy)
        return True

    def vote(self, person, proposal, support):
        active = self.proposals.get(proposal)
        if (type(support) is not bool or not active or person not in self.residents
                or str(person) in active.votes):
            return False
        active.votes[str(person)] = support
        return True

    def finish_proposals(self):
        for proposal in tuple(self.proposals.values()):
            if self.day < proposal.deadline and len(proposal.votes) < len(self.residents):
                continue
            votes = sum(proposal.votes.values())
            accepted = votes > len(proposal.votes) // 2 and votes >= max(1, len(self.residents) // 3)
            if accepted:
                if proposal.policy in ("lower_tax", "raise_tax"):
                    self.tax = clamp(self.tax + (3 if proposal.policy == "raise_tax" else -3), 0, 35)
                else:
                    site = self.find_site()
                    accepted = bool(site and self.build(proposal.policy, *site, authority="council"))
            self.approval = clamp(self.approval + (4 if accepted else -2))
            self.record("passed" if accepted else "rejected", proposal.policy)
            del self.proposals[proposal.id]

    def election(self):
        candidates = sorted(self.residents.values(), key=lambda p: (-p.reputation, p.id))[:3]
        if not candidates:
            self.mayor = 0
            return
        scores = dict.fromkeys((p.id for p in candidates), 0)
        for voter in self.residents.values():
            favorite = max(candidates, key=lambda p: (
                p.reputation + voter.relations.get(str(p.id), {}).get("trust", 0) // 2
                + (self.approval - 55 if p.id == self.mayor else 0), -p.id,
            ))
            scores[favorite.id] += 1
        self.mayor = max(candidates, key=lambda p: (scores[p.id], p.reputation, -p.id)).id
        self.term_until = self.day + 30
        self.record("election", self.residents[self.mayor].name)

    def invest(self, technology, *, authority="player"):
        if authority == "player" and self.settings.mode == "observer":
            return False
        if technology not in self.technology:
            return False
        level = self.technology[technology]
        cost, research = 95 * (level + 1), 18 * (level + 1)
        if level >= 3 or self.treasury < cost or self.research < research:
            return False
        labs = [b for b in self.buildings.values() if b.kind == "lab" and b.condition > 15]
        if not labs:
            return False
        self.treasury -= cost
        labs[0].balance += cost
        self.research -= research
        self.technology[technology] += 1
        self.record("technology", technology)
        return True

    def migrate(self, person):
        if len(self.residents) <= 2 or person.id not in self.residents:
            return False
        self.treasury += person.balance
        for building in self.buildings.values():
            if building.owner == person.id:
                building.owner = 0
        for resident in self.residents.values():
            resident.relations.pop(str(person.id), None)
        for proposal in self.proposals.values():
            proposal.votes.pop(str(person.id), None)
            if proposal.author == person.id:
                proposal.author = 0
        del self.residents[person.id]
        if self.mayor == person.id:
            self.election()
        self.record("migration", person.name)
        self.assign_homes()
        return True

    def event(self, kind, *, manual=False):
        if manual and self.settings.mode != "sandbox" or kind not in EVENTS:
            return False
        rng = self.rng()
        foods = [b for b in self.buildings.values() if b.stock["food"] > 0]
        if kind == "shortage":
            if not foods:
                return False
            for b in foods:
                b.stock["food"] //= 2
            self.prices["food"] = min(12, self.prices["food"] + 2)
        elif kind == "growth":
            for resident in self.residents.values():
                resident.happiness = clamp(resident.happiness + 3)
            for factory in (b for b in self.buildings.values() if b.kind == "factory"):
                factory.stock["goods"] += max(1, len(self.residents) // 4)
        elif kind == "unemployment":
            employed = [resident for resident in self.residents.values() if resident.employer]
            if not employed:
                return False
            for resident in rng.sample(employed, min(2, len(employed))):
                resident.occupation, resident.employer = "", 0
                resident.unemployed_until = self.tick + TICKS_PER_DAY
                resident.happiness = clamp(resident.happiness - 7)
        elif kind == "festival":
            if self.treasury < 15:
                return False
            venue = next((b for b in self.buildings.values() if b.kind in ("market", "park")), None)
            if venue is None:
                return False
            self.treasury -= 15
            venue.balance += 15
            for resident in self.residents.values():
                resident.happiness = clamp(resident.happiness + 10)
        elif kind == "discovery":
            self.research = min(5000, self.research + 12)
        elif kind in ("infrastructure", "storm"):
            for b in rng.sample(list(self.buildings.values()), min(len(self.buildings), 3 if kind == "storm" else 1)):
                b.condition = clamp(b.condition - 18)
                if kind == "storm":
                    b.stock["food"] = max(0, b.stock["food"] - 3)
            self.assign_homes()
        elif kind == "donation":
            donor = max(self.residents.values(), key=lambda p: p.balance, default=None)
            if not donor or donor.balance < 5:
                return False
            amount = min(15, donor.balance // 4)
            donor.balance -= amount
            self.treasury += amount
            donor.reputation = clamp(donor.reputation + 7)
        elif kind == "arrival":
            return self.add_resident() is not None
        elif kind == "migration":
            resident = min(self.residents.values(), key=lambda p: p.happiness, default=None)
            return bool(resident and self.migrate(resident))
        elif kind == "outage":
            self.outage_until = max(self.outage_until, self.tick + max(3, 12 - self.technology["energy"] * 3))
            for resident in self.residents.values():
                resident.happiness = clamp(resident.happiness - 4)
        self.record(kind)
        return True

    def daily(self):
        for building in self.buildings.values():
            maintenance = BUILDINGS[building.kind][2]
            if building.kind in PUBLIC or building.kind == "house":
                paid = min(maintenance, self.treasury)
                self.treasury -= paid
                building.balance += paid
            else:
                paid = min(maintenance, building.balance)
                building.balance -= paid
                self.treasury += paid
            building.condition = clamp(building.condition + 1 if paid == maintenance else building.condition - 3)
            if building.kind == "market":
                self.supply_market(building)
        self.assign_homes()
        for product, maximum in (("food", 12), ("goods", 18)):
            supply = sum(b.stock[product] for b in self.buildings.values() if b.kind == "market")
            self.prices[product] = clamp(self.prices[product] + (1 if self.demand[product] > supply or supply == 0 else -1),
                                         1 if product == "food" else 2, maximum)
            self.demand[product] = 0
        if self.day >= self.term_until:
            self.election()
        if (self.day - 1) % 360 == 0:
            for resident in self.residents.values():
                resident.age += 1
        if self.day % 9 == 0 and self.average("happiness") >= 60 and all(p.home for p in self.residents.values()):
            housing = sum(b.capacity for b in self.buildings.values() if b.kind == "house" and b.condition > 15)
            if len(self.residents) < housing:
                self.add_resident()
        if self.day % 7 == 0 and self.average("happiness") < 33:
            self.event("migration")
        rng = self.rng()
        event_rate = {"easy": 5, "normal": 4, "hard": 3}[self.settings.difficulty]
        if rng.randrange(event_rate) == 0:
            self.event(rng.choice(EVENTS))
        if self.settings.mode == "observer":
            if self.day % 5 == 0 and sum(b.stock["food"] for b in self.buildings.values()) < len(self.residents):
                self.propose("farm", self.mayor)
            if self.day % 7 == 0:
                tech = min(TECHNOLOGIES, key=self.technology.get)
                self.invest(tech, authority="council")
        self.approval = clamp((self.approval * 4 + int(self.average("happiness"))) // 5)
        self.record_stats()
        self.food_produced = 0

    def step(self, *, reserved=()):
        self.tick += 1
        self.service_visits.clear()
        for person in tuple(self.residents.values()):
            person.hunger = clamp(person.hunger + {"easy": 4, "normal": 5, "hard": 6}[self.settings.difficulty])
            person.energy = clamp(person.energy - 2)
            if person.hunger >= 80:
                person.health = clamp(person.health - 3)
                person.happiness = clamp(person.happiness - 2)
            if not person.home:
                person.happiness = clamp(person.happiness - 1)
            if person.activity == "idle" and person.id not in reserved:
                self.plan(person, *self.automatic_action(person))
            for _ in range(4):
                if not person.route:
                    break
                person.x, person.y = person.route.pop(0)
            if person.activity != "idle" and not person.route:
                self.execute(person, person.activity, person.target)
                person.activity, person.target = "idle", 0
        self.finish_proposals()
        if self.tick % TICKS_PER_DAY == 0:
            self.daily()

    def average(self, attribute):
        return sum(getattr(person, attribute) for person in self.residents.values()) / max(1, len(self.residents))

    def money_supply(self):
        return (self.treasury + sum(p.balance for p in self.residents.values())
                + sum(b.balance for b in self.buildings.values()))

    def set_tax(self, rate):
        if self.settings.mode == "observer" or type(rate) is not int or not 0 <= rate <= 35:
            return False
        self.tax = rate
        return True

    def sandbox_resource(self, resource, quantity):
        if self.settings.mode != "sandbox" or type(quantity) is not int or not quantity or abs(quantity) > 5000:
            return False
        if resource == "treasury" and self.treasury + quantity >= 0 and self.money_supply() + quantity <= MAX_MONEY:
            self.treasury += quantity
            return True
        if resource in PRODUCTS:
            market = next((b for b in self.buildings.values() if b.kind == "market"), None)
            if market and market.stock[resource] + quantity >= 0:
                market.stock[resource] += quantity
                return True
        return False

    def record_stats(self):
        self.stats.append({
            "day": self.day, "population": len(self.residents), "happiness": round(self.average("happiness"), 1),
            "health": round(self.average("health"), 1), "education": round(self.average("knowledge"), 1),
            "employment": sum(bool(person.employer) for person in self.residents.values()),
            "food": self.food_produced, "cash": self.money_supply(), "treasury": self.treasury,
            "price": self.prices["food"], "goods_price": self.prices["goods"],
            "technology": sum(self.technology.values()),
        })
        del self.stats[:-MAX_STATS]
