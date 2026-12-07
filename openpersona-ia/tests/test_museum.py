from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chat_local.museum import CASES, MuseumDialog, observations


class Witness:
    reply = "1"

    def stream_chat_events(self, *args, **kwargs):
        if self.reply is None:
            raise OSError("offline")
        yield "content", self.reply


def ask(dialog):
    dialog.question.setText("O que aconteceu?")
    dialog.ask.click()
    for _ in range(200):
        if dialog.request is None:
            return
        QTest.qWait(10)
    raise AssertionError("Witness timed out")


def test_museum_cases_and_limits():
    app = QApplication.instance() or QApplication([])
    witness = Witness()
    dialog = MuseumDialog(None, witness, "local")
    for index, case in enumerate(CASES):
        dialog.cases.setCurrentIndex(index)
        assert not dialog.guess.isEnabled()
        for invalid in (None, "", "99"):
            witness.reply = invalid
            ask(dialog)
            assert not dialog.history and dialog.question.text()
        witness.reply = "1"
        for _ in range(5):
            ask(dialog)
        assert observations(case)[0] in dialog.log.toPlainText()
        assert not dialog.ask.isEnabled() and not dialog.question.isEnabled()
        dialog.item.setCurrentIndex(dialog.item.findData(case.item))
        dialog.room.setCurrentIndex(dialog.room.findData(case.room))
        dialog.guess.click()
        assert "Caso resolvido!" in dialog.log.toPlainText()
        assert not dialog.guess.isEnabled()
        dialog.restart.click()
        assert not dialog.history
        dialog.item.setCurrentIndex(dialog.item.findData(CASES[(index + 1) % len(CASES)].item))
        dialog.room.setCurrentIndex(dialog.room.findData(case.room))
        dialog.guess.click()
        assert "incorreto" in dialog.log.toPlainText()
        assert case.clues in dialog.log.toPlainText()
    dialog.close()
    app.processEvents()


def test_museum_difficulty_changes_question_budget_on_restart():
    app = QApplication.instance() or QApplication([])
    dialog = MuseumDialog(None, Witness(), "local")
    try:
        for difficulty, limit in (("easy", 7), ("hard", 3)):
            dialog.difficulty_combo.setCurrentIndex(dialog.difficulty_combo.findData(difficulty))
            dialog.restart.click()
            for _ in range(limit):
                ask(dialog)
            assert len(dialog.history) == 2 * limit
            assert not dialog.question.isEnabled()
    finally:
        dialog.close()
        app.processEvents()
