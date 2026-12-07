from itertools import product

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chat_local import coop_game
from chat_local.coop_game import CoopGameDialog, DOOR_COLORS, DOOR_SYMBOLS, Sector, new_sectors


@pytest.mark.parametrize(("difficulty", "count"), [("easy", 2), ("normal", 3), ("hard", 4)])
def test_each_game_uses_distinct_symbols_and_colors(difficulty, count):
    sectors = new_sectors(difficulty)

    assert len(sectors) == 3
    shapes_seen = set()
    colors_seen = set()
    for sector in sectors:
        shapes = set(sector.shapes)
        colors = set(sector.colors)
        assert shapes <= DOOR_SYMBOLS.keys()
        assert colors <= DOOR_COLORS.keys()
        assert len(shapes) == len(colors) == count
        assert shapes.isdisjoint(shapes_seen)
        assert colors.isdisjoint(colors_seen)
        assert sorted(sector.doors()) == sorted(product(shapes, colors))
        shapes_seen.update(shapes)
        colors_seen.update(colors)


def test_copilot_lie_is_decided_once_for_each_sector(monkeypatch):
    rolls = iter((0.10, 0.25, 0.80))
    monkeypatch.setattr(coop_game, "random", lambda: next(rolls))
    first, second, third = new_sectors()
    assert first.reported_color in first.colors[1:]
    assert second.reported_color == second.color
    assert third.reported_color == third.color


def test_lying_copilot_keeps_false_color_and_game_reveals_it(monkeypatch):
    first = Sector(
        "Observatório", ("Círculo", "Triângulo", "Losango"),
        ("Azul", "Rosa", "Amarelo"), reported_color_index=2,
    )
    second = Sector("Hangar", ("Estrela", "Quadrado"), ("Verde", "Roxo"))
    monkeypatch.setattr(coop_game, "new_sectors", lambda difficulty: (first, second))
    prompts = []

    class Copilot:
        def stream_chat_events(self, model, messages, *args, **kwargs):
            prompts.append(messages[0]["content"])
            yield "content", "Meu sensor indica Azul."

    app = QApplication.instance() or QApplication([])
    dialog = CoopGameDialog(None, Copilot(), "local")
    try:
        for _ in range(2):
            dialog.ask.click()
            for _ in range(200):
                if dialog.request is None:
                    break
                QTest.qWait(10)
            assert dialog.request is None
            assert dialog.history[-1]["content"] == "Meu sensor mostra a cor Amarelo."
        assert prompts[0] == prompts[1]
        assert "cor Amarelo" in prompts[0] and "Azul" not in prompts[0]
        assert "mentiu" not in dialog.radio.toPlainText()

        dialog.door_buttons[dialog.paths.index((first.shape, first.reported_color))].click()
        assert dialog.round_index == 0
        dialog.door_buttons[dialog.paths.index((first.shape, first.color))].click()
        assert dialog.round_index == 1
        assert "o copiloto mentiu. A cor certa era Azul." in dialog.radio.toPlainText()
    finally:
        dialog.close()
        app.processEvents()


def test_coop_difficulty_changes_lie_chance_and_door_count_on_restart(monkeypatch):
    monkeypatch.setattr(coop_game, "random", lambda: 0.10)
    app = QApplication.instance() or QApplication([])
    dialog = CoopGameDialog(None, None, "local")
    try:
        assert all(sector.copilot_lies for sector in dialog.sectors)
        assert sum(not button.isHidden() for button in dialog.door_buttons) == 9
        monkeypatch.setattr(coop_game, "random", lambda: 0.40)
        dialog.difficulty_combo.setCurrentIndex(dialog.difficulty_combo.findData("hard"))
        dialog.restart.click()
        assert all(sector.copilot_lies for sector in dialog.sectors)
        assert sum(not button.isHidden() for button in dialog.door_buttons) == 16
        dialog.difficulty_combo.setCurrentIndex(dialog.difficulty_combo.findData("easy"))
        dialog.restart.click()
        assert not any(sector.copilot_lies for sector in dialog.sectors)
        assert sum(not button.isHidden() for button in dialog.door_buttons) == 4
    finally:
        dialog.close()
        app.processEvents()
