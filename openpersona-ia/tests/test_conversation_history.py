import json
from threading import Event
from time import monotonic, sleep

import pytest
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialogButtonBox

from chat_local import app as app_module
from chat_local.backup import create_backup, import_backup
from chat_local.database import Database
from chat_local.ollama import OllamaClient


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path, monkeypatch, qt_app):
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["local"])
    parent = app_module.MainWindow()
    parent.show()
    try:
        yield parent
    finally:
        if parent.isVisible():
            parent.close()
        parent.deleteLater()
        qt_app.processEvents()


def wait_for(predicate):
    deadline = monotonic() + 5
    while not predicate() and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert predicate()


def click_dialog_action(checked=False, scope=None, cancel=False):
    dialog = QApplication.activeModalWidget()
    if checked:
        dialog.findChild(QCheckBox).setChecked(True)
    if scope:
        combo = dialog.findChild(QComboBox)
        combo.setCurrentIndex(combo.findData(scope))
    buttons = dialog.findChild(QDialogButtonBox)
    role = QDialogButtonBox.ButtonRole.RejectRole if cancel else QDialogButtonBox.ButtonRole.AcceptRole
    next(button for button in buttons.buttons() if buttons.buttonRole(button) == role).click()


def invoke_message_action(window, action, message_id):
    window.handle_message_action(QUrl(f"chat-action://{window.message_action_token}/{action}/{message_id}"))


def test_reset_stops_generation_and_new_ollama_request_uses_only_new_context(window, monkeypatch):
    entered = Event()
    cancelled = Event()
    calls = []

    def stream(self, model, messages, *args, **kwargs):
        calls.append((model, messages))
        if len(calls) == 1:
            yield "content", "Resposta parcial antiga"
            entered.set()
            assert cancelled.wait(timeout=5)
        else:
            yield "content", "Resposta nova"

    monkeypatch.setattr(OllamaClient, "_stream_chat_events", stream)
    monkeypatch.setattr(OllamaClient, "cancel_current_request", lambda _: cancelled.set())
    window.create_chat("Persona Aurora", system_prompt="Use exemplos de astronomia.", fast_mode=True)
    chat_id = window.chat_id
    persona_id = window.database.save_persona_template("Aurora", {"model": "local"})
    with window.database.connection as db:
        db.execute("INSERT INTO chat_personas VALUES (?, ?)", (chat_id, persona_id))
        db.execute("INSERT INTO persona_memory VALUES (?, ?)", (persona_id, "Prefere exemplos curtos."))
    before = window.database.get_chat(chat_id)
    window.input_edit.setPlainText("Pergunta que ficará só no histórico")
    window.send_message()
    wait_for(entered.is_set)
    QTimer.singleShot(0, click_dialog_action)
    window.reset_persona_context()
    wait_for(lambda: window.worker_thread is None)
    assert cancelled.is_set()
    messages = window.database.list_messages(chat_id)
    assert [row["content"] for row in messages] == [
        "Pergunta que ficará só no histórico", "Resposta parcial antiga", "",
    ]
    assert messages[1]["interrupted"] and messages[2]["context_reset"]
    assert "Contexto da persona reiniciado." in window.messages_edit.toPlainText()
    assert not window.continue_button.isVisible()
    after = window.database.get_chat(chat_id)
    for key in ("title", "model", "system_prompt", "icon_path", "fast_mode", "block_repetitive_thinking"):
        assert after[key] == before[key]
    window.close()

    reopened = app_module.MainWindow(initial_chat_id=chat_id)
    try:
        assert "Resposta parcial antiga" in reopened.messages_edit.toPlainText()
        assert reopened.database.list_context_messages(chat_id) == []
        reopened.input_edit.setPlainText("Pergunta depois do reinício")
        reopened.send_message()
        wait_for(lambda: reopened.worker_thread is None)
        model, payload = calls[-1]
        assert model == "local"
        system, question = payload
        assert app_module.DEFAULT_RESPONSE_INSTRUCTION in system["content"]
        assert "Use exemplos de astronomia." in system["content"]
        assert "Prefere exemplos curtos." in system["content"]
        assert question == {"role": "user", "content": "Pergunta depois do reinício"}
    finally:
        reopened.close()


def test_reset_confirmation_can_clear_only_the_linked_persona_memory(window):
    window.create_chat("Com memória")
    database = window.database
    chat_id = window.chat_id
    shared = database.save_persona_template("Compartilhada", {"model": "local"})
    other = database.save_persona_template("Outra", {"model": "local"})
    linked_chat = database.create_chat("Vinculado", "local")
    with database.connection as db:
        db.executemany("INSERT INTO chat_personas VALUES (?, ?)", [(chat_id, shared), (linked_chat, shared)])
        db.executemany("INSERT INTO persona_memory VALUES (?, ?)", [(shared, "Remover"), (other, "Preservar")])
    QTimer.singleShot(0, lambda: click_dialog_action(cancel=True))
    window.reset_persona_context()
    assert database.context_cutoff(chat_id) == 0
    QTimer.singleShot(0, lambda: click_dialog_action(checked=True))
    window.reset_persona_context()
    assert database.context_cutoff(chat_id) > 0
    assert database.context_cutoff(linked_chat) == 0
    assert list(map(tuple, database.connection.execute("SELECT * FROM persona_memory"))) == [(other, "Preservar")]


def test_delete_user_and_assistant_updates_search_pins_and_shared_assets(window, tmp_path):
    window.create_chat("Origem")
    chat_id = window.chat_id
    other = window.database.create_chat("Outro", "local")
    window.attachments_dir.mkdir(exist_ok=True)
    shared = window.attachments_dir / "shared.png"
    managed = window.attachments_dir / "exclusive.png"
    external = tmp_path / "external.png"
    for path in (shared, managed, external):
        path.write_bytes(b"asset")
    window.database.add_message(other, "user", "referência compartilhada", [str(shared)])
    question = window.database.add_message(
        chat_id, "user", "termo que só existe aqui", [str(shared), str(managed), str(external)],
    )
    reply = window.database.add_message(chat_id, "assistant", "resposta fixada")
    window.database.set_pinned(chat_id, reply, True)
    window.set_simple_mode(True)
    window.render_current_chat()
    assert window.messages_edit.toPlainText().count("Excluir mensagem") == 2
    window.chat_search.setText("termo que só existe aqui")
    assert window.chat_list.count() == 1
    QTimer.singleShot(0, lambda: click_dialog_action(scope="only"))
    invoke_message_action(window, "delete-message", question)
    assert "termo que só existe aqui" not in window.messages_edit.toPlainText()
    assert window.chat_list.count() == 0
    assert shared.exists() and external.exists() and not managed.exists()
    assert len(window.database.list_messages(other)) == 1
    assert [row["id"] for row in window.database.research_pins()] == [reply]

    QTimer.singleShot(0, lambda: click_dialog_action(scope="only"))
    invoke_message_action(window, "delete-message", reply)
    assert window.database.research_pins() == []
    assert window.database.list_messages(chat_id) == []
    reopened = Database(window.database.path)
    try:
        assert reopened.list_context_messages(chat_id) == []
    finally:
        reopened.close()


@pytest.mark.parametrize("scope", ["later", "all"])
def test_delete_range_and_clear_preserve_other_chats_and_persona(window, scope):
    window.create_chat("Aurora", system_prompt="Instruções de Aurora", fast_mode=True)
    chat_id = window.chat_id
    database = window.database
    previous = database.add_message(chat_id, "user", "Preservada antes do marco")
    database.reset_chat_context(chat_id)
    target = database.add_message(chat_id, "user", "Pergunta posterior")
    database.add_message(chat_id, "assistant", "Resposta posterior")
    other = database.create_chat("Outro", "local")
    database.add_message(other, "assistant", "Não é desta conversa")
    backup = json.dumps(create_backup(database), ensure_ascii=False)
    window.render_current_chat()
    QTimer.singleShot(0, lambda: click_dialog_action(scope=scope))
    invoke_message_action(window, "delete-message", target)
    assert database.get_chat(chat_id)["title"] == "Aurora"
    assert database.get_chat(chat_id)["system_prompt"] == "Instruções de Aurora"
    assert [row["content"] for row in database.list_messages(other)] == ["Não é desta conversa"]
    assert database.list_context_messages(chat_id) == []
    active = database.list_messages(chat_id)
    if scope == "later":
        assert len(active) == 2 and active[0]["id"] == previous and active[1]["context_reset"]
    else:
        assert active == []
    restored = Database(database.path.with_name("from-backup.sqlite"))
    try:
        import_backup(restored, json.loads(backup), database.path.parent / "backup-assets")
        restored_chat = next(chat for chat in restored.list_chats() if chat["title"] == "Aurora")
        assert [row["content"] for row in restored.list_context_messages(restored_chat["id"])] == [
            "Pergunta posterior", "Resposta posterior",
        ]
    finally:
        restored.close()


def test_delete_cannot_run_while_a_worker_is_active(window, monkeypatch):
    window.create_chat("Em andamento")
    mid = window.database.add_message(window.chat_id, "user", "Presente")
    def unexpected(*args):
        pytest.fail("Deletion should be blocked before confirmation")
    monkeypatch.setattr(app_module, "confirm_message_deletion", unexpected)
    window.worker_thread = object()
    try:
        invoke_message_action(window, "delete-message", mid)
        assert "Aguarde" in window.status_label.text()
        assert window.database.list_messages(window.chat_id)[0]["id"] == mid
    finally:
        window.worker_thread = None


def test_revision_rejects_responses_that_finish_after_a_different_window_edits(tmp_path):
    path = tmp_path / "shared.sqlite"
    first, second = Database(path), Database(path)
    try:
        chat_id = first.create_chat("Uma conversa", "local")
        user = first.add_message(chat_id, "user", "Pergunta")
        response = first.add_message(chat_id, "assistant", "Resposta anterior")
        revision = first.get_chat(chat_id)["history_revision"]
        assert second.delete_messages(chat_id, user, "only") == []
        assert first.add_message(chat_id, "assistant", "Resposta atrasada", expected_revision=revision) is None
        assert not first.update_message(response, "Regeneração atrasada", "", False, expected_revision=revision)
        assert [row["content"] for row in first.list_messages(chat_id)] == ["Resposta anterior"]
    finally:
        first.close()
        second.close()


def test_deleting_through_a_reset_marker_does_not_reactivate_old_context(tmp_path):
    database = Database(tmp_path / "boundaries.sqlite")
    try:
        chat = database.create_chat("Conversa", "local")
        preserved = database.add_message(chat, "user", "Histórico preservado")
        target = database.add_message(chat, "assistant", "Excluir a partir daqui")
        database.reset_chat_context(chat)
        marker = database.context_cutoff(chat)
        database.add_message(chat, "user", "Mensagem posterior")
        answer = database.add_message(chat, "assistant", "Resposta posterior")
        assert database.branch_chat(chat, target, "Ramificação antiga") is None
        branch = database.branch_chat(chat, answer, "Ramificação nova")
        assert [row["content"] for row in database.list_context_messages(branch)] == [
            "Mensagem posterior", "Resposta posterior",
        ]
        database.delete_messages(chat, target, "later")
        assert [row["id"] for row in database.list_messages(chat)] == [preserved, marker]
        assert database.list_context_messages(chat) == []
    finally:
        database.close()
