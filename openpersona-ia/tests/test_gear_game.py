import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chat_local.gear_game import Assembly, GearGameDialog, STAGES, STAGES_BY_DIFFICULTY
from chat_local.ollama import OllamaError


@pytest.mark.parametrize(
    "stage",
    [pytest.param(stage, id=f"{difficulty}-{stage.length}")
     for difficulty, stages in STAGES_BY_DIFFICULTY.items() for stage in stages],
)
def test_every_stage_has_a_legal_solution(stage):
    board = Assembly(stage)

    def solve():
        if board.complete:
            return True
        for move in board.legal_moves():
            assert board.play(move.id)
            if solve():
                return True
            board.chain.pop()
        return False

    assert solve()
    assert len(board.chain) == stage.length
    assert not board.legal_moves()


def test_assembly_rejects_illegal_moves_and_can_get_stuck():
    board = Assembly(STAGES[1])
    assert not board.play("A1")
    assert not board.play("P2")
    assert board.chain == []
    assert board.play("P1")
    assert not board.play("P1")
    assert board.play("A3")
    assert not board.complete
    assert board.legal_moves() == ()


def test_copilot_failure_and_retry_leave_same_board():
    class Client:
        calls = []

        def stream_chat_events(self, model, messages, *args, **kwargs):
            self.calls.append(messages[-1]["content"])
            if len(self.calls) == 1:
                raise OllamaError("conexão indisponível")
            yield "content", "P2" if len(self.calls) == 2 else "A1"

    def wait_for_move():
        for _ in range(150):
            if dialog.request is None:
                return
            QTest.qWait(10)
        pytest.fail("Copilot request did not finish")

    app = QApplication.instance() or QApplication([])
    client = Client()
    dialog = GearGameDialog(None, client, "local")
    try:
        dialog.piece_buttons["P1"].click()
        wait_for_move()
        assert [piece.id for piece in dialog.assembly.chain] == ["P1"]
        assert not dialog.retry.isHidden()
        dialog.retry.click()
        wait_for_move()
        assert [piece.id for piece in dialog.assembly.chain] == ["P1"]
        assert not dialog.retry.isHidden()
        dialog.retry.click()
        wait_for_move()
        assert len(client.calls) == 3 and len(set(client.calls)) == 1
        assert "Legal IDs for your turn: A1." in client.calls[0]
        assert [piece.id for piece in dialog.assembly.chain] == ["P1", "A1"]
        dialog.piece_buttons["P2"].click()
        assert dialog.assembly.complete and dialog.next_stage.text() == "Próxima fase"
        dialog.next_stage.click()
        dialog.piece_buttons["P4"].click()
        assert "Sem saída" in dialog.status.text()
        dialog.restart.click()
        assert not dialog.assembly.chain and dialog.assembly.player_turn
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


def test_difficulty_applies_to_new_game_and_restart_keeps_it():
    app = QApplication.instance() or QApplication([])
    dialog = GearGameDialog(None, None, "local")
    try:
        assert dialog.active_difficulty == "normal"
        dialog.difficulty.setCurrentIndex(dialog.difficulty.findData("hard"))
        dialog.restart.click()
        assert dialog.assembly.stage is STAGES[0]
        dialog.new_game.click()
        assert dialog.active_difficulty == "hard"
        assert set(dialog.piece_buttons) == {"P1", "P2", "P3", "A1", "A2"}
        dialog.difficulty.setCurrentIndex(dialog.difficulty.findData("easy"))
        assert dialog.assembly.stage is STAGES_BY_DIFFICULTY["hard"][0]
        dialog.new_game.click()
        assert dialog.active_difficulty == "easy"
        assert all(len(stage.pieces) == stage.length for stage in dialog.stages)
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()
