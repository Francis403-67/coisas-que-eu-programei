import json
import time
from io import BytesIO

import pytest
from Chessnut import Game
from PySide6.QtWidgets import QApplication

import chat_local.app as app_module
from chat_local.chess_game import ChessDialog, ChessMatch, model_candidates
from chat_local.database import Database
from chat_local.ollama import OllamaClient, OllamaError


def test_chess_validates_moves_and_recognizes_checkmate():
    match = ChessMatch()
    assert len(match.legal_moves) == 20
    assert not match.play("e2e5")
    for move in ("f2f3", "e7e5", "g2g4", "d8h4"):
        assert match.play(move)
    assert match.result() == "Xeque-mate. As pretas venceram."
    assert not match.play("e2e4")


def test_chess_difficulty_changes_moves_available_to_model():
    match = ChessMatch()
    for move in ("f2f3", "e7e5", "g2g4"):
        assert match.play(move)
    fen = match.game.get_fen()
    moves = match.legal_moves
    easy = model_candidates(fen, moves, "easy")
    assert len(set(easy)) == 3 and set(easy) <= set(moves)
    assert model_candidates(fen, moves, "normal") == moves
    assert model_candidates(fen, moves, "hard") == ("d8h4",)


def test_chess_difficulty_applies_on_new_match():
    app = QApplication.instance() or QApplication([])
    dialog = ChessDialog(None, OllamaClient(), ["local"], "local")
    try:
        dialog.difficulty_combo.setCurrentIndex(dialog.difficulty_combo.findData("hard"))
        assert dialog.difficulty == "normal"
        dialog.new_game.click()
        assert dialog.difficulty == "hard"
    finally:
        dialog.close()
        app.processEvents()


def test_chess_supports_castling_promotion_and_en_passant():
    castling = ChessMatch("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
    assert castling.play("e1g1")
    assert castling.game.board.get_piece(Game.xy2i("f1")) == "R"
    promotion = ChessMatch("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    assert "a7a8n" in promotion.legal_moves
    assert promotion.play("a7a8q")
    assert promotion.game.board.get_piece(Game.xy2i("a8")) == "Q"
    en_passant = ChessMatch("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    assert en_passant.play("e5d6")
    assert en_passant.game.board.get_piece(Game.xy2i("d5")) == " "
    assert ChessMatch("4k3/8/8/8/8/8/8/4K3 w - - 0 1").result() == "Empate por material insuficiente."


def test_ollama_is_given_only_legal_choices_and_invalid_moves_are_rejected(monkeypatch):
    requests = []
    moves = iter(("e2e4", "e2e5"))

    def fake_urlopen(req, **kwargs):
        requests.append(json.loads(req.data))
        body = {"message": {"content": json.dumps({"move": next(moves)})}}
        return BytesIO(json.dumps(body).encode())

    monkeypatch.setattr("chat_local.ollama.request.urlopen", fake_urlopen)
    client = OllamaClient()
    legal = ("d2d4", "e2e4")
    assert client.choose_chess_move("local", Game.default_fen, legal) == "e2e4"
    assert requests[0]["model"] == "local"
    assert requests[0]["format"]["properties"]["move"]["enum"] == list(legal)
    assert Game.default_fen in requests[0]["messages"][1]["content"]
    with pytest.raises(OllamaError, match="ilegal"):
        client.choose_chess_move("local", Game.default_fen, legal)


def test_app_chess_keeps_position_after_invalid_model_move(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    requests = []

    class FakeOllama:
        def list_models(self):
            return ["modelo-local"]

        def choose_chess_move(self, model, fen, legal_moves):
            requests.append((model, fen, legal_moves))
            return "h8h1" if len(requests) == 1 else "e7e5"

    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "chess.sqlite3"))
    window = app_module.MainWindow()
    try:
        window.open_chess()
        dialog = window.chess_dialog
        dialog.cells[Game.xy2i("e2")].click()
        dialog.cells[Game.xy2i("e4")].click()
        wait_for_model(app, dialog)
        assert dialog.match.game.move_history == ["e2e4"]
        assert "ilegal" in dialog.status.text()
        assert not dialog.retry.isHidden()
        dialog.retry.click()
        wait_for_model(app, dialog)
        assert dialog.match.game.move_history == ["e2e4", "e7e5"]
        assert requests[0] == requests[1]
        assert dialog.history.item(0).text() == "1.   e2e4   ·   e7e5"
        assert dialog.status.text() == "Sua vez."
        dialog.close()
        window.open_chess()
        assert window.chess_dialog is dialog
        assert dialog.match.game.move_history == ["e2e4", "e7e5"]
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def wait_for_model(app, dialog):
    deadline = time.monotonic() + 3
    while dialog.waiting and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert not dialog.waiting
