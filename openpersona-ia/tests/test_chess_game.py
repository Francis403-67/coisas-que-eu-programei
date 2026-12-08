import json
import sys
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


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux persona invitation")
def test_invited_chat_persona_comments_on_the_full_match_and_can_retry(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    requests = []
    replies = iter(("e7e5", "d8h4"))

    def review(self, model, messages, temperature, **limits):
        requests.append((model, messages, temperature, limits))
        if len(requests) == 1:
            raise OllamaError("Ollama indisponível")
        yield "content", "O segundo lance decidiu a partida."

    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["adversario", "persona"])
    monkeypatch.setattr(OllamaClient, "choose_chess_move", lambda *args: next(replies))
    monkeypatch.setattr(OllamaClient, "stream_chat_events", review)
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    window = app_module.MainWindow()
    try:
        window.database.save_persona_template("Clara", {
            "model": "persona", "system_prompt": "Seja uma treinadora paciente.", "temperature": 0.3,
        })
        chat_id = window.database.create_chat("Treinadora do chat", "persona", "Fale como uma treinadora.", 0.3)
        window.database.add_message(chat_id, "user", "Texto do histórico que não pertence ao xadrez.")
        hidden_id = window.database.create_chat("Chat ocultado", "persona")
        window.database.set_chat_hidden(hidden_id, True)
        window.open_chess()
        dialog = window.chess_dialog
        assert [dialog.guest_combo.itemText(i) for i in range(dialog.guest_combo.count())] == [
            "Sem persona convidada", "Clara", "Chat · Treinadora do chat",
        ]
        dialog.guest_combo.setCurrentIndex(2)
        window.open_chess()
        assert dialog.guest_combo.currentText() == "Chat · Treinadora do chat"
        dialog.cells[Game.xy2i("f2")].click()
        dialog.cells[Game.xy2i("f3")].click()
        wait_for_model(app, dialog)
        assert not dialog.guest_combo.isEnabled()
        assert requests == []
        dialog.cells[Game.xy2i("g2")].click()
        dialog.cells[Game.xy2i("g4")].click()
        wait_for_model(app, dialog)
        wait_for_review(app, dialog)
        assert not dialog.retry_review.isHidden()
        model, messages, temperature, limits = requests[0]
        assert model == "persona" and temperature == 0.3
        assert limits["think"] is False
        assert "Fale como uma treinadora." in messages[0]["content"]
        assert "Treinadora do chat" in messages[0]["content"]
        assert not any("Texto do histórico" in message["content"] for message in messages)
        assert "Xeque-mate. As pretas venceram." in messages[1]["content"]
        assert messages[1]["content"].splitlines()[-4:] == [
            "1. Brancas · Peão f2f3", "1... Pretas · Peão e7e5",
            "2. Brancas · Peão g2g4", "2... Pretas · Dama d8h4",
        ]
        assert dialog.match.game.get_fen() in messages[1]["content"]

        dialog.guest_combo.setCurrentIndex(0)
        dialog.retry_review.click()
        wait_for_review(app, dialog)
        assert requests[0] == requests[1]
        assert dialog.details.currentWidget() is dialog.review_panel
        assert dialog.review_text.toPlainText() == "O segundo lance decidiu a partida."
        assert dialog.history.count() == 2
        dialog.new_game.click()
        assert not dialog.details.isTabVisible(1)
        assert dialog.history.count() == 0
        assert dialog.guest is None
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def wait_for_review(app, dialog):
    deadline = time.monotonic() + 3
    while dialog.reviewing and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert not dialog.reviewing
