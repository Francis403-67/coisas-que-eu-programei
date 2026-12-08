from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from chat_local import app as ui
from chat_local.activities import ModelActivity
from chat_local.coop_game import CoopGameDialog
from chat_local.database import Database
from chat_local.museum import MuseumDialog, observations
from chat_local.projects import ProjectsDialog


def test_projects_group_existing_items_and_remove_deleted_links(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(ui.OllamaClient, "list_models", lambda _: ["local"])
    window = ui.MainWindow()
    db = window.database.connection
    try:
        chat = window.database.create_chat("Astronomia", "local")
        persona = window.database.save_persona_template("Mentora", {"model": "local"})
        with db:
            prompt = db.execute("INSERT INTO saved_prompts(name, body) VALUES ('Perguntar', 'Explique a Lua.')").lastrowid
            project = db.execute("INSERT INTO projects(name) VALUES ('Ciência')").lastrowid
        dialog = ProjectsDialog(window)
        for kind, identifier in (("chats", chat), ("personas", persona), ("prompts", prompt)):
            dialog.lists[kind].item(0).setCheckState(Qt.CheckState.Checked)
            assert tuple(db.execute(f"SELECT * FROM project_{kind}").fetchone()) == (project, identifier)
        window.database.delete_chat(chat)
        assert db.execute("SELECT * FROM project_chats").fetchone() is None
        dialog.close()
    finally:
        window.close()
        app.processEvents()


def test_blind_comparison_hides_model_names_until_vote(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui, "Database", lambda _: Database(tmp_path / "blind.db"))
    monkeypatch.setattr(ui.OllamaClient, "list_models", lambda _: ["first", "second"])
    window = ui.MainWindow()
    try:
        dialog = ModelActivity(window)
        monkeypatch.setattr(dialog, "ask", lambda *_: None)
        monkeypatch.setattr("chat_local.activities.shuffle", lambda order: order.reverse())
        dialog.source.setPlainText("Explique a Lua")
        dialog.blind.setChecked(True)
        dialog.begin()
        assert all(selector.isHidden() for selector in dialog.models)
        assert dialog.comparison_order == ["second", "first"]
        dialog.vote(0)
        assert dialog.models[0].currentText() == "second"
        assert "A = second" in dialog.status.text()
        dialog.close()
    finally:
        window.close()
        app.processEvents()


def test_museum_challenge_checks_evidence_and_station_checks_previous_color():
    app = QApplication.instance() or QApplication([])
    museum = MuseumDialog(None, None, "local")
    museum.challenge.setChecked(True)
    museum.restart.click()
    museum.item.setCurrentIndex(museum.item.findData(museum.case.item))
    museum.room.setCurrentIndex(museum.room.findData(museum.case.room))
    assert not museum.guess.isEnabled()
    clues = observations(museum.case)
    museum.evidence.addItem(clues[-1], len(clues))
    museum.evidence.setCurrentIndex(1)
    museum.guess.click()
    assert "Caso resolvido!" in museum.log.toPlainText()
    museum.close()

    station = CoopGameDialog(None, None, "local")
    station.detective_toggle.setChecked(True)
    station.restart.click()
    station.round_index = 1
    station.load_sector()
    station.has_hint = station.symbol_shared = True
    sector = station.sectors[1]
    door = station.paths.index((sector.shape, sector.color))
    station.choose_door(door)
    assert station.round_index == 1
    station.previous_color.setCurrentIndex(station.previous_color.findData(station.sectors[0].color))
    station.choose_door(door)
    assert station.round_index == 2
    station.close()
    app.processEvents()


def test_saved_persona_memory_reaches_only_linked_conversations(tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    app = QApplication.instance() or QApplication([])
    requests = []

    class Client:
        def list_models(self):
            return ["local"]

        def stream_chat_events(self, model, messages, *args, **kwargs):
            requests.append(messages[0]["content"])
            yield "content", "Entendido."

    monkeypatch.setattr(ui, "Database", lambda _: Database(tmp_path / "memory.db"))
    monkeypatch.setattr(ui, "OllamaClient", Client)
    window = ui.MainWindow()
    try:
        persona_id = window.database.save_persona_template("Mentora", {"model": "local"})
        with window.database.connection as db:
            db.execute("INSERT INTO persona_memory VALUES (?, ?)", (persona_id, "Estudo japonês."))
        window.create_chat_from_persona(window.database.list_persona_templates()[0])
        window.input_edit.setPlainText("Olá")
        window.send_message()
        for _ in range(200):
            if window.worker_thread is None:
                break
            QTest.qWait(10)
        assert window.worker_thread is None and "Estudo japonês." in requests[-1]
        window.create_chat("Outra conversa", model="local")
        window.input_edit.setPlainText("Olá")
        window.send_message()
        for _ in range(200):
            if window.worker_thread is None:
                break
            QTest.qWait(10)
        assert window.worker_thread is None and "Estudo japonês." not in requests[-1]
    finally:
        window.close()
        app.processEvents()


def test_editing_a_question_forks_history_without_modifying_original(tmp_path):
    db = Database(tmp_path / "edit.db")
    try:
        chat = db.create_chat("Teste", "local")
        first = db.add_message(chat, "user", "Primeira")
        db.add_message(chat, "assistant", "Resposta anterior")
        question = db.add_message(chat, "user", "Pergunta errada", ["imagem.png"])
        db.add_message(chat, "assistant", "Resposta descartada da ramificação")
        branch = db.branch_chat(chat, question, "Editada", edited_question="Pergunta corrigida")
        messages = db.list_messages(branch)
        assert [row["content"] for row in messages] == [
            "Primeira", "Resposta anterior", "Pergunta corrigida",
        ]
        assert messages[-1]["image_paths"] == '["imagem.png"]'
        assert db.list_messages(chat)[2]["content"] == "Pergunta errada"
        assert db.branch_chat(chat, first, "Inválida") is None
    finally:
        db.close()
