import json
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QPushButton

from chat_local import app as app_module
from chat_local.ollama import OllamaClient
from chat_local.society.engine import (
    BUILDINGS, EVENTS, JOBS, MAX_LOG, MAX_STATS, POLICIES, POPULATIONS,
    TECHNOLOGIES, TICKS_PER_DAY, Settings, Society,
)
from chat_local.society.ollama import SocietyOllama, decision_prompt, valid_decision
from chat_local.society.persistence import SocietyStore, decode, encode, import_society
from chat_local.society.ui import SocietyDialog


@pytest.mark.parametrize("population", POPULATIONS)
def test_seeded_societies_evolve_without_creating_money(population):
    settings = Settings(population=population, seed=91)
    a, b = Society.create(settings), Society.create(settings)
    assert encode(a) == encode(b)
    assert a.money_supply() == settings.initial_money
    assert len(a.residents) == population
    assert len({(place.x, place.y) for place in a.buildings.values()}) == len(a.buildings)
    for _ in range(48):
        a.step()
        assert a.money_supply() == settings.initial_money
        assert all(p.balance >= 0 and min(p.inventory.values()) >= 0 for p in a.residents.values())
        assert all(p.balance >= 0 and min(p.stock.values()) >= 0 for p in a.buildings.values())
    assert a.day == 5 and len(a.stats) == 5
    restored = decode(encode(a))
    assert encode(a) == encode(restored)
    restored.step()
    a.step()
    assert encode(a) == encode(restored)


def test_needs_moving_and_validated_trades():
    world = Society.create(Settings())
    person = world.residents[1]
    market = next(b for b in world.buildings.values() if b.kind == "market")
    supply = world.money_supply()
    person.hunger, person.energy = 90, 25
    assert world.automatic_action(person) == ("eat", 0)
    assert world.execute(person, "eat", 0)
    assert (person.hunger, person.inventory["food"]) == (38, 1)
    assert world.execute(person, "rest", person.home)
    assert person.energy == 60
    begin = (person.x, person.y)
    assert world.plan(person, "buy", market.id)
    assert person.route and begin != (market.x, market.y)
    for _ in range(30):
        if person.activity == "idle":
            break
        world.step()
    assert person.activity == "idle"
    assert (person.x, person.y) == (market.x, market.y)
    assert person.inventory["food"] == 2
    assert world.money_supply() == supply
    market.stock["food"] = 0
    assert not world.trade(person, market, "food", buying=True)
    assert not world.trade(person, market, "undefined", buying=True)
    assert not world.plan(person, "open", 99999)
    world.step(reserved=(person.id,))
    assert person.activity == "idle"


def test_all_professions_have_effects_and_wages_are_conserved():
    world = Society.create(Settings(population=20))
    supply = world.money_supply()
    workers = {p.occupation: p for p in world.residents.values() if p.occupation}
    assert set(workers) == set(JOBS)
    worker = workers["farmer"]
    farm = world.buildings[worker.employer]
    before = farm.stock["food"]
    assert world.work(worker, farm)
    assert farm.stock["food"] > before and world.food_produced > 0
    worker = workers["merchant"]
    market = world.buildings[worker.employer]
    market.stock["food"] = 0
    assert world.work(worker, market) and market.stock["food"] > 0
    worker = workers["worker"]
    factory = world.buildings[worker.employer]
    before = factory.stock["goods"]
    assert world.work(worker, factory) and factory.stock["goods"] > before
    worker = workers["doctor"]
    patient = world.residents[1]
    patient.health = 30
    assert world.work(worker, world.buildings[worker.employer]) and patient.health > 30
    worker = workers["teacher"]
    patient.knowledge = 0
    assert world.work(worker, world.buildings[worker.employer]) and patient.knowledge > 0
    worker = workers["builder"]
    farm.condition = 30
    assert world.work(worker, world.buildings[worker.employer]) and farm.condition > 30
    worker = workers["administrator"]
    approval = world.approval
    assert world.work(worker, world.buildings[worker.employer]) and world.approval > approval
    worker = workers["researcher"]
    assert world.work(worker, world.buildings[worker.employer]) and world.research > 0
    assert world.money_supply() == supply


def test_construction_policies_difficulty_and_technology():
    world = Society.create(Settings(mode="mayor", initial_money=3000))
    cash = world.money_supply()
    assert set(place.kind for place in world.buildings.values()) == set(BUILDINGS)
    assert not world.build("farm", 4, 4)
    plot = world.find_site()
    assert world.build("farm", *plot)
    assert not world.build("school", *plot)
    assert world.money_supply() == cash
    assert world.set_tax(19) and not world.set_tax(80)
    assert world.propose("lower_tax")
    prop = next(iter(world.proposals))
    first = next(iter(world.residents))
    assert world.vote(first, prop, True) and not world.vote(first, prop, False)
    for person in list(world.residents)[1:]:
        world.vote(person, prop, True)
    world.finish_proposals()
    assert world.tax == 16 and not world.proposals
    world.research = 90
    assert all(tech in world.technology for tech in TECHNOLOGIES)
    assert world.invest("energy") and world.technology["energy"] == 1
    assert world.money_supply() == cash
    world.tick = (world.term_until - 1) * TICKS_PER_DAY
    world.daily()
    assert world.term_until == world.day + 30
    observer = Society.create(Settings(mode="observer"))
    assert not observer.build("farm", *observer.find_site()) and not observer.set_tax(0)


def test_relationships_event_effects_and_sandbox():
    world = Society.create(Settings(mode="sandbox", initial_money=2400), (("Clara", "Prefere cooperar."),))
    a, b = list(world.residents.values())[:2]
    assert (a.name, a.persona) == ("Clara", "Prefere cooperar.")
    b.hunger = 65
    old_food = a.inventory["food"] + b.inventory["food"]
    assert world.interact(a, b, helping=True)
    assert a.inventory["food"] + b.inventory["food"] == old_food
    assert a.relations[str(b.id)]["cooperation"] == 1
    assert b.relations[str(a.id)]["trust"] > 0
    supply = world.money_supply()
    for event in EVENTS:
        initial = encode(world)
        assert world.event(event, manual=True), event
        assert initial != encode(world)
        assert world.money_supply() == supply
    assert world.sandbox_resource("treasury", 40)
    assert world.money_supply() == supply + 40
    assert not world.sandbox_resource("food", -5000)
    for _ in range(MAX_LOG + 4):
        world.record("festival")
    for _ in range(MAX_STATS + 4):
        world.record_stats()
    assert len(world.log) == MAX_LOG and len(world.stats) == MAX_STATS
    for _ in range(40):
        a.remember("spoke", "Morador")
    assert len(a.history) == 24 and a.memory_counts["spoke"] >= 16


def test_save_multiple_rename_delete_and_reject_corruption(tmp_path):
    store = SocietyStore(tmp_path / "societies.sqlite")
    path = tmp_path / "export.json"
    first = Society.create(Settings(city="Aurora", seed=47))
    second = Society.create(Settings(city="Akari", seed=48))
    first.step()
    a, b = store.save(first), store.save(second)
    assert a != b and len(store.list()) == 2
    store.rename(a, "Aurora — dia 1")
    path.write_text(encode(first), encoding="utf-8")
    assert encode(import_society(path)) == encode(first)
    store.close()
    store = SocietyStore(tmp_path / "societies.sqlite")
    try:
        assert any(name == "Aurora — dia 1" for _, name, _ in store.list())
        assert encode(store.load(a)) == encode(first)
        store.delete(b)
        assert len(store.list()) == 1
        broken = json.loads(encode(first))
        broken["residents"][0]["balance"] = -1
        with pytest.raises(ValueError):
            decode(json.dumps(broken))
        broken = json.loads(encode(first))
        broken["buildings"][1]["x"] = broken["buildings"][0]["x"]
        broken["buildings"][1]["y"] = broken["buildings"][0]["y"]
        with pytest.raises(ValueError):
            decode(json.dumps(broken))
    finally:
        store.close()


def test_structured_decisions_cannot_invent_actions_targets_or_reasons():
    world = Society.create(Settings())
    resident = world.residents[1]
    choices = world.legal_actions(resident)
    prompt, context, schema = decision_prompt(world, resident)
    assert "exact target" in prompt and context["money"] == resident.balance
    assert "age" not in context and "other_residents" not in context
    assert set(schema["required"]) == {"action", "target", "reason"}
    assert valid_decision({"action": "eat", "target": 0, "reason": "needs"}, choices) == ("eat", 0, "needs")
    for invalid in (
        {"action": "shell", "target": 0, "reason": "needs"},
        {"action": "eat", "target": False, "reason": "needs"},
        {"action": "eat", "target": 999, "reason": "needs"},
        {"action": "eat", "target": 0, "reason": "insult"},
        {"action": "eat", "target": 0, "reason": "needs", "balance": 999},
    ):
        assert valid_decision(invalid, choices) is None


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


def wait_until(condition):
    limit = monotonic() + 5
    while not condition() and monotonic() < limit:
        QApplication.processEvents()
        sleep(0.01)
    assert condition()


def test_queue_pacing_limits_and_offline_failure(qt_app):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_error(503)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    client = SocietyOllama(f"http://127.0.0.1:{server.server_port}", lambda _model: (1024, 64))
    results = []
    client.finished.connect(lambda data, error: results.append((data, error)))
    try:
        assert client.submit("local", "instructions", {}, {})
        assert not client.submit("local", "instructions", {}, {})
        wait_until(lambda: bool(results))
        assert results == [(None, "offline")]
        assert requests[0]["options"]["num_ctx"] == 1024
        assert requests[0]["options"]["num_predict"] == 64
    finally:
        client.cancel()
        client.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        server.shutdown()
        server.server_close()
        worker.join()


@pytest.mark.skipif(not app_module.supports_desktop_tools(), reason="Desktop games")
def test_game_card_pause_and_resume_with_rules_when_ai_unavailable(tmp_path, qt_app, monkeypatch):
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["local"])
    window = app_module.MainWindow()
    try:
        assert any(w.accessibleName() == "Jogar OpenPersona Society"
                   for w in window.games_tab.findChildren(QPushButton))
        dialog = SocietyDialog(window, "local")
        try:
            dialog.set_world(Society.create(Settings(model="local", decision_interval=1, autosave_days=1)))
            monkeypatch.setattr(dialog.ai, "submit", lambda *args: True)
            dialog.resume()
            dialog.advance()
            assert dialog.inflight is not None
            before = dialog.world.tick
            dialog.pause()
            assert dialog.inflight is None
            dialog.advance()
            assert dialog.world.tick == before
            dialog.resume()
            dialog.advance()
            dialog.advance()
            assert dialog.inflight is not None
            dialog.ai_finished(None, "offline")
            assert "regras locais" in dialog.status.text()
            dialog.world.tick = TICKS_PER_DAY - 1
            dialog.advance()
            assert dialog.world.tick == TICKS_PER_DAY and dialog.entry is not None
            assert dialog.store.load(dialog.entry).tick == dialog.world.tick
        finally:
            dialog.reject()
            dialog.deleteLater()
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()
