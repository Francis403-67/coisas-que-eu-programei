import base64
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

import chat_local.app as app_module
from chat_local.database import Database


def test_image_chat_copy_regenerate_and_search(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    requests = []
    warnings = []

    class FakeOllama:
        def list_models(self):
            return ["qwen3-vl:4b"]

        def stream_chat_events(
            self, model, messages, temperature, cancel_event=None, think=None
        ):
            requests.append((model, messages, temperature, think))
            yield "thinking", "Vou observar a imagem."
            yield "content", "Resposta de teste"

        def cancel_current_request(self):
            return None

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        lambda parent, title, message: warnings.append(message),
    )

    image_path = tmp_path / "foto.png"
    image = QPixmap(8, 8)
    image.fill()
    assert image.save(str(image_path))

    window = app_module.MainWindow()
    try:
        window.create_chat()
        window.system_edit.setPlainText("Você é especialista em visão.")
        window.input_edit.setPlainText("Descreva a imagem")
        window.pending_images.append(str(image_path))
        window.update_attachment_label()
        window.send_message()

        wait_for_response(app, window)

        assert requests[0][0] == "qwen3-vl:4b"
        assert requests[0][3] is None
        assert requests[0][1][0]["role"] == "system"
        assert "Não repita a pergunta nem ideias" in requests[0][1][0]["content"]
        assert "Você é especialista em visão." in requests[0][1][0]["content"]
        assert requests[0][1][-1]["images"] == [
            base64.b64encode(image_path.read_bytes()).decode("ascii")
        ]
        assert window.database.list_messages(window.chat_id)[0]["image_paths"] == (
            f'["{image_path}"]'
        )
        assistant_message = window.database.list_messages(window.chat_id)[1]
        assert assistant_message["thinking"] == "Vou observar a imagem."
        assert window.thinking_edit.toPlainText() == "Vou observar a imagem."
        window.open_chat(window.chat_list.currentItem())
        assert window.thinking_edit.toPlainText() == "Vou observar a imagem."
        assert window.thinking_toggle.isEnabled()

        window.copy_last_response()
        assert app.clipboard().text() == "Resposta de teste"

        window.regenerate_response()
        wait_for_response(app, window)
        assert len(requests) == 2
        assert [message["role"] for message in window.database.list_messages(window.chat_id)] == [
            "user",
            "assistant",
        ]

        monkeypatch.setattr(
            app_module.QInputDialog,
            "getText",
            lambda *args, **kwargs: ("Conversa renomeada", True),
        )
        window.rename_chat()
        assert window.database.get_chat(window.chat_id)["title"] == "Conversa renomeada"

        other_chat_id = window.database.create_chat("Outro assunto", "qwen3-vl:4b")
        window.database.add_message(other_chat_id, "user", "frase pesquisável")
        window.chat_search.setText("pesquisável")
        assert window.chat_list.count() == 1
        assert window.chat_list.item(0).text() == "Outro assunto"

        window.database.add_message(window.chat_id, "user", "imagem repetitiva")
        window.generating_chat_id = window.chat_id
        window.finish_response("", "pensamento parcial")
        assert "qwen3-vl:4b" in warnings[-1]
        assert "Regenerar resposta" in warnings[-1]
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def wait_for_response(app, window):
    deadline = time.monotonic() + 5
    while window.worker_thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert window.worker_thread is None


def test_abort_generation_saves_partial_thinking(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    warnings = []

    class SlowOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

        def stream_chat_events(
            self, model, messages, temperature, cancel_event=None, think=None
        ):
            yield "thinking", "Analisando parcialmente."
            cancel_event.wait(timeout=5)
            if not cancel_event.is_set():
                yield "content", "Resposta completa."

        def cancel_current_request(self):
            return None

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "abort.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", SlowOllama)
    monkeypatch.setattr(
        app_module.QMessageBox,
        "warning",
        lambda parent, title, message: warnings.append(message),
    )
    window = app_module.MainWindow()
    try:
        window.create_chat()
        window.input_edit.setPlainText("Pergunta demorada")
        window.send_message()

        deadline = time.monotonic() + 2
        while not window.thinking_edit.toPlainText() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert window.thinking_edit.toPlainText() == "Analisando parcialmente."
        assert not window.abort_button.isHidden()

        window.abort_generation()
        wait_for_response(app, window)

        messages = window.database.list_messages(window.chat_id)
        assert messages[-1]["role"] == "assistant"
        assert messages[-1]["content"] == ""
        assert messages[-1]["thinking"] == "Analisando parcialmente."
        assert messages[-1]["interrupted"] == 1
        assert "interrompida" in window.status_label.text()
        assert window.abort_button.isHidden()
        assert not warnings
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_fast_conversation_persona_disables_extended_thinking(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    think_options = []

    class FastOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

        def stream_chat_events(
            self, model, messages, temperature, cancel_event=None, think=None
        ):
            think_options.append(think)
            if think is not False:
                yield "thinking", "Pensamento estendido."
            yield "content", "Oi! Como você está?"

        def cancel_current_request(self):
            return None

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "fast-chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", FastOllama)
    window = app_module.MainWindow()
    try:
        window.create_chat(
            "Conversa rápida",
            "Converse de forma leve e breve.",
            fast_mode=True,
        )
        assert window.database.get_chat(window.chat_id)["fast_mode"] == 1
        window.input_edit.setPlainText("Oi")
        window.send_message()
        wait_for_response(app, window)

        assert think_options == [False]
        assert window.database.list_messages(window.chat_id)[-1]["content"] == (
            "Oi! Como você está?"
        )
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
