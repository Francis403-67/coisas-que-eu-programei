import json
import sys
import time
from io import BytesIO

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton

from chat_local import app as app_module
from chat_local.ollama import OllamaClient, OllamaError
from chat_local.tic_tac_toe import WINNING_LINES, winning_line


def test_winning_lines_and_draw():
    for line in WINNING_LINES:
        board = ["X" if square in line else "" for square in range(9)]
        assert winning_line(board) == line
    assert not winning_line(list("XOXXOOOXX"))


def test_ollama_receives_only_empty_squares_and_rejects_an_occupied_one(monkeypatch):
    requests = []

    def fake_urlopen(request, **kwargs):
        requests.append(json.loads(request.data))
        return BytesIO(b'{"message":{"content":"{\\"square\\":5}"}}')

    monkeypatch.setattr("chat_local.ollama.request.urlopen", fake_urlopen)
    with pytest.raises(OllamaError, match="casa inválida"):
        OllamaClient().choose_tic_tac_toe_move("local", ("", "", "", "", "X", "", "", "", ""))
    assert requests[0]["model"] == "local"
    assert requests[0]["format"]["properties"]["square"]["enum"] == [1, 2, 3, 4, 6, 7, 8, 9]
    assert "4 | X | 6" in requests[0]["messages"][1]["content"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux games tab")
def test_game_from_menu_retries_failed_move_and_resets_after_win(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["chat", "opponent"])
    requests = []

    def choose_move(self, model, board):
        requests.append((model, board))
        if len(requests) == 1:
            raise OllamaError("Não foi possível obter a jogada do Ollama.")
        return 3 if len(requests) == 2 else 4

    monkeypatch.setattr(OllamaClient, "choose_tic_tac_toe_move", choose_move)
    window = app_module.MainWindow()
    results = {}

    def play_through_menu():
        game = app.activeModalWidget()
        try:
            game.cells[0].click()
            wait_for_move(app, game)
            results["failed"] = (game.board.copy(), game.retry.isVisible())
            game.retry.click()
            wait_for_move(app, game)
            game.cells[1].click()
            wait_for_move(app, game)
            game.cells[2].click()
            results["finished"] = (game.status.text(), [cell.isEnabled() for cell in game.cells])
            game.new_game.click()
            results["reset"] = game.board.copy()
        finally:
            game.reject()

    try:
        window.tabs.setCurrentWidget(window.games_tab)
        window.games_model_combo.setCurrentText("opponent")
        play = next(button for button in window.games_tab.findChildren(QPushButton)
                    if button.accessibleName() == "Jogar Jogo da Velha")
        QTimer.singleShot(0, play_through_menu)
        play.click()
        assert results["failed"] == (["X"] + [""] * 8, True)
        assert results["finished"] == ("Você venceu!", [False] * 9)
        assert results["reset"] == [""] * 9
        assert [model for model, _ in requests] == ["opponent"] * 3
        assert requests[0] == requests[1]
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def wait_for_move(app, game):
    deadline = time.monotonic() + 3
    while game.waiting and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert not game.waiting
