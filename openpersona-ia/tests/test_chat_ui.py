import base64
import os
import sys
import time
import json
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPointF, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QBoxLayout, QDialogButtonBox, QListWidget, QToolButton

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
        assert json.loads(window.database.list_messages(window.chat_id)[0]["image_paths"]) == [
            str(image_path)
        ]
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
        assert not warnings

        window.database.add_message(window.chat_id, "user", "imagem repetitiva")
        window.generating_chat_id = window.chat_id
        window.finish_response("", "pensamento parcial")
        assert "Resposta direta" in warnings[-1]
        assert "Regenerar resposta" in warnings[-1]
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_create_desktop_shortcut_opens_the_selected_chat(tmp_path, monkeypatch):
    from chat_local import platform_support

    monkeypatch.setattr(platform_support, "is_windows", lambda: False)
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "shortcut-chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    monkeypatch.setattr(
        app_module,
        "get_desktop_directory",
        lambda: tmp_path / "Desktop",
    )
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        lambda *args: None,
    )

    window = app_module.MainWindow()
    try:
        window.create_chat("Conversa curta")
        chat_id = window.chat_id
        window.create_desktop_shortcut()

        shortcut = tmp_path / "Desktop" / "Conversa curta.desktop"
        assert shortcut.is_file()
        if os.name != "nt":
            assert shortcut.stat().st_mode & 0o111

        content = shortcut.read_text(encoding="utf-8")
        assert f"--chat-id {chat_id}" in content
        assert "Type=Application" in content

        opened = app_module.MainWindow(initial_chat_id=chat_id)
        assert opened.chat_id == chat_id
        opened.close()
        opened.deleteLater()
        app.processEvents()
    finally:
        window.close()
        window.deleteLater()


def test_speak_last_response_uses_portuguese_and_can_be_stopped(
    tmp_path,
    monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    calls = []

    class FakeSignal:
        def connect(self, callback):
            self.callback = callback

    class FakeVoice:
        def __init__(self, locale):
            self._locale = locale

        def name(self):
            return "Portuguese (Brazil)"

        def locale(self):
            return self._locale

    class FakeSpeech:
        State = app_module.QTextToSpeech.State
        stateChanged = FakeSignal()

        @staticmethod
        def availableEngines():
            return ["speechd"]

        def __init__(self, engine, parent):
            calls.append(("engine", engine))
            self._locale = app_module.QLocale("pt_BR")
            self._voice = FakeVoice(self._locale)

        def state(self):
            return self.State.Ready

        def availableLocales(self):
            return [app_module.QLocale("pt_BR"), app_module.QLocale("en_US")]

        def availableVoices(self):
            return [FakeVoice(self._locale)]

        def setLocale(self, locale):
            calls.append(("locale", locale.name()))
            self._locale = locale

        def voice(self):
            return self._voice

        def setVoice(self, voice):
            calls.append(("voice", voice.name()))
            self._voice = voice

        def setRate(self, rate):
            calls.append(("rate", rate))

        def setPitch(self, pitch):
            calls.append(("pitch", pitch))

        def setVolume(self, volume):
            calls.append(("volume", volume))

        def stop(self):
            calls.append(("stop",))

        def say(self, text):
            calls.append(("say", text))

        def errorReason(self):
            return "erro simulado"

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "voice-chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "QTextToSpeech", FakeSpeech)
    monkeypatch.setattr(
        app_module,
        "OllamaClient",
        type("FakeOllama", (), {"list_models": lambda self: ["qwen3.5:2b"]}),
    )

    window = app_module.MainWindow()
    try:
        window.create_chat()
        window.database.add_message(window.chat_id, "assistant", "Olá, tudo bem?")
        window.speak_last_response()

        assert ("engine", "speechd") in calls
        assert ("locale", "pt_BR") in calls
        assert ("voice", "Portuguese (Brazil)") in calls
        assert calls[-1] == ("say", "Olá, tudo bem?")

        window.on_speech_state_changed(FakeSpeech.State.Speaking)
        assert window.stop_speech_button.isEnabled()
        window.stop_speech()
        assert calls[-1] == ("stop",)
    finally:
        window.close()
        window.deleteLater()


def test_voice_settings_dialog_saves_language_voice_and_audio_controls(
    tmp_path,
    monkeypatch,
):
    app = QApplication.instance() or QApplication([])
    calls = []

    class FakeSignal:
        def connect(self, callback):
            self.callback = callback

    class FakeVoice:
        def __init__(self, locale):
            self._locale = locale

        def name(self):
            return (
                "Portuguese (Brazil)"
                if self._locale.name() == "pt_BR"
                else "English (US)"
            )

        def locale(self):
            return self._locale

    class FakeSpeech:
        State = app_module.QTextToSpeech.State
        stateChanged = FakeSignal()

        @staticmethod
        def availableEngines():
            return ["speechd"]

        def __init__(self, engine, parent):
            self._locale = app_module.QLocale("pt_BR")
            self._voice = FakeVoice(self._locale)

        def state(self):
            return self.State.Ready

        def availableLocales(self):
            return [app_module.QLocale("pt_BR"), app_module.QLocale("en_US")]

        def availableVoices(self):
            return [FakeVoice(self._locale)]

        def setLocale(self, locale):
            self._locale = locale
            self._voice = FakeVoice(locale)

        def voice(self):
            return self._voice

        def setVoice(self, voice):
            self._voice = voice
            calls.append(("voice", voice.name()))

        def setRate(self, rate):
            calls.append(("rate", rate))

        def setPitch(self, pitch):
            calls.append(("pitch", pitch))

        def setVolume(self, volume):
            calls.append(("volume", volume))

        def stop(self):
            return None

        def say(self, text):
            calls.append(("say", text))

        def errorReason(self):
            return "erro simulado"

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "voice-config-chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "QTextToSpeech", FakeSpeech)
    monkeypatch.setattr(
        app_module,
        "OllamaClient",
        type("FakeOllama", (), {"list_models": lambda self: ["qwen3.5:2b"]}),
    )

    def accept_voice_dialog(dialog):
        language_combo, voice_combo = dialog.findChildren(app_module.QComboBox)
        language_combo.setCurrentIndex(language_combo.findData("en_US"))
        voice_combo.setCurrentIndex(0)
        rate, pitch = dialog.findChildren(app_module.QDoubleSpinBox)
        rate.setValue(0.4)
        pitch.setValue(-0.2)
        volume = dialog.findChild(app_module.QSpinBox)
        volume.setValue(35)
        dialog.findChild(app_module.QPushButton, "previewVoiceButton").click()
        dialog.findChild(app_module.QCheckBox).setChecked(True)
        return app_module.QDialog.DialogCode.Accepted

    monkeypatch.setattr(app_module.QDialog, "exec", accept_voice_dialog)

    window = app_module.MainWindow()
    try:
        window.create_chat("Conversa com voz")
        window.open_voice_settings()

        assert window.database.get_voice_settings() == {
            "language": "en_US",
            "voice_id": "en_US::English (US)",
            "rate": "0.4",
            "pitch": "-0.2",
            "volume": "0.35",
            "auto_read": "1",
        }
        assert ("say", "Olá! Esta é uma prévia da voz selecionada.") in calls
        assert ("rate", 0.4) in calls
        assert ("pitch", -0.2) in calls
        assert ("volume", 0.35) in calls

        def accept_persona_voice_dialog(dialog):
            use_default = dialog.findChild(app_module.QCheckBox)
            use_default.setChecked(False)
            language_combo, voice_combo = dialog.findChildren(app_module.QComboBox)
            language_combo.setCurrentIndex(language_combo.findData("en_US"))
            voice_combo.setCurrentIndex(0)
            return app_module.QDialog.DialogCode.Accepted

        monkeypatch.setattr(app_module.QDialog, "exec", accept_persona_voice_dialog)
        window.open_persona_voice_settings()
        chat = window.database.get_chat(window.chat_id)
        assert chat["voice_language"] == "en_US"
        assert chat["voice_id"] == "en_US::English (US)"

        window.generating_chat_id = window.chat_id
        window.finish_response("Resposta automática", "")
        assert ("say", "Resposta automática") in calls
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_favorites_stay_at_top_and_message_search_navigates(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "favorite-search.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)

    window = app_module.MainWindow()
    try:
        window.create_chat("Conversa recente")
        recent_id = window.chat_id
        older_id = window.database.create_chat("Conversa antiga", "qwen3.5:2b")
        window.open_chat(window.chat_list.item(0))
        window.favorite_chat_button.click()

        assert window.database.get_chat(recent_id)["is_favorite"] == 1
        assert window.chat_list.item(0).data(256) == recent_id

        window.messages_edit.setPlainText(
            "primeira ocorrência\noutra linha\nprimeira ocorrência"
        )
        window.message_search_edit.setText("primeira")
        window.find_next_message_match()
        assert window.messages_edit.textCursor().selectedText() == "primeira"
        window.find_next_message_match()
        assert window.messages_edit.textCursor().selectedText() == "primeira"
        window.find_previous_message_match()
        assert window.messages_edit.textCursor().selectedText() == "primeira"
        assert older_id != recent_id
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_continue_interrupted_response_appends_to_saved_message(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    requests = []

    class ContinuingOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

        def stream_chat_events(
            self, model, messages, temperature, cancel_event=None, think=None
        ):
            requests.append(messages)
            yield "content", "Parte final."

        def cancel_current_request(self):
            return None

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "continue-chat.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", ContinuingOllama)

    window = app_module.MainWindow()
    try:
        window.create_chat("Conversa interrompida")
        chat_id = window.chat_id
        window.database.add_message(chat_id, "user", "Explique o assunto.")
        message_id = window.database.add_message(
            chat_id,
            "assistant",
            "Parte inicial",
            thinking="Primeiro pensamento",
            interrupted=True,
        )
        window.open_chat(window.chat_list.currentItem())
        assert window.continue_button.isEnabled()
        window.continue_response()
        wait_for_response(app, window)

        messages = window.database.list_messages(chat_id)
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert messages[-1]["id"] == message_id
        assert messages[-1]["content"] == "Parte inicial\nParte final."
        assert messages[-1]["thinking"] == "Primeiro pensamento"
        assert messages[-1]["interrupted"] == 0
        assert requests[0][-2]["role"] == "assistant"
        assert requests[0][-1]["role"] == "user"
        assert "Não repita" in requests[0][-1]["content"]
        assert not window.continue_button.isEnabled()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_disconnect_saves_partial_answer_and_allows_continue_in_simple_mode(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    requests = []

    class UnstableOllama:
        def list_models(self):
            return ["modelo"]

        def stream_chat_events(self, model, messages, temperature, cancel_event=None, think=None):
            requests.append(messages)
            if len(requests) == 1:
                yield "thinking", "Analisando"
                yield "content", "Primeira parte."
                raise app_module.OllamaError("Conexão perdida")
            yield "content", " Segunda parte."

    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "disconnect.sqlite3"))
    monkeypatch.setattr(app_module, "OllamaClient", UnstableOllama)
    window = app_module.MainWindow()
    try:
        window.create_chat()
        window.set_simple_mode(True)
        window.input_edit.setPlainText("Conte uma história")
        window.send_message()
        wait_for_response(app, window)

        partial = window.database.list_messages(window.chat_id)[-1]
        assert partial["content"] == "Primeira parte."
        assert partial["thinking"] == "Analisando"
        assert partial["interrupted"] == 1
        assert window.continue_button.isEnabled() and not window.continue_button.isHidden()
        url = f"chat-action://{window.message_action_token}/continue/{partial['id']}"
        assert url in window.messages_edit.toHtml()
        window.handle_message_action(QUrl(url))
        wait_for_response(app, window)

        messages = window.database.list_messages(window.chat_id)
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert messages[-1]["id"] == partial["id"]
        assert messages[-1]["content"] == "Primeira parte. Segunda parte."
        assert not messages[-1]["interrupted"]
        assert requests[1][-2]["content"] == partial["content"]
        assert window.continue_button.isHidden()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_paste_drop_remove_and_send_image_attachments(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    model_messages = []

    class FakeOllama:
        def list_models(self):
            return ["modelo"]

        def stream_chat_events(self, model, messages, temperature, cancel_event=None, think=None):
            model_messages.extend(messages)
            yield "content", "Imagem recebida."

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    window = app_module.MainWindow()
    try:
        window.create_chat()
        image = QImage(12, 12, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))
        app.clipboard().setImage(image)
        window.input_edit.paste()
        pasted = Path(window.pending_images[0])
        assert pasted.is_file()
        assert not window.attachment_preview.isHidden()

        original = tmp_path / "foto.png"
        assert image.save(str(original))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(original))])
        drop = QDropEvent(
            QPointF(1, 1), Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
            mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        window.input_edit.dropEvent(drop)
        assert drop.isAccepted() and drop.dropAction() == Qt.DropAction.CopyAction
        copied = Path(window.pending_images[1])
        assert copied.is_file()
        assert window.attachment_preview.items.count() == 2

        thumbnail = window.attachment_preview.items.itemAt(0).widget()
        thumbnail.findChild(QToolButton).click()
        assert not pasted.exists()
        assert copied.is_file() and original.is_file()

        window.send_message()
        wait_for_response(app, window)
        stored = window.database.list_messages(window.chat_id)[0]
        assert json.loads(stored["image_paths"]) == [str(copied)]
        assert model_messages[-1]["images"] == [base64.b64encode(copied.read_bytes()).decode("ascii")]
        assert window.attachment_preview.isHidden()

        window.input_edit.paste()
        discarded = Path(window.pending_images[0])
        window.clear_pending_images()
        assert not discarded.exists()
        assert copied.is_file()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def wait_for_response(app, window):
    deadline = time.monotonic() + 5
    while window.worker_thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert window.worker_thread is None


def test_regeneration_preserves_history_until_a_complete_markdown_reply(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    warnings = []
    requests = []

    class FakeOllama:
        def list_models(self):
            return ["modelo-teste"]

        def stream_chat_events(self, model, messages, temperature, cancel_event, think):
            requests.append(messages)
            if len(requests) == 1:
                yield "content", "Incompleta"
                raise app_module.OllamaError("Conexão perdida")
            yield "content", "**Nova resposta**\n\n```python\nprint('oi')\n```"

    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "chat.sqlite3"))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    monkeypatch.setattr(app_module.QMessageBox, "warning", lambda *args: warnings.append(args[-1]))

    window = app_module.MainWindow()
    try:
        window.create_chat()
        chat_id = window.chat_id
        window.database.add_message(chat_id, "user", "Pergunta")
        answer_id = window.database.add_message(chat_id, "assistant", "Resposta anterior")
        window.render_current_chat()
        window.regenerate_response()
        wait_for_response(app, window)
        assert warnings == ["Conexão perdida"]
        assert window.database.list_messages(chat_id)[-1]["content"] == "Resposta anterior"
        assert "Incompleta" not in window.messages_edit.toPlainText()

        window.regenerate_response()
        wait_for_response(app, window)
        assert [message["role"] for message in requests[-1]] == ["system", "user"]
        assert window.database.list_messages(chat_id)[-1]["id"] == answer_id
        assert "font-weight:700;\">Nova resposta" in window.messages_edit.toHtml()
        assert "<pre" in window.messages_edit.toHtml()
        assert "Copiar código" in window.messages_edit.toPlainText()
        window.handle_message_action(QUrl(f"chat-action://{window.message_action_token}/code/{answer_id}"))
        assert app.clipboard().text() == "print('oi')"
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_persona_library_creates_an_independent_chat(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    database_path = tmp_path / "personas.sqlite3"

    class FakeOllama:
        def list_models(self):
            return ["outro-modelo", "modelo-da-persona"]

    def save_and_use(dialog):
        dialog.save_current()
        assert dialog.start.isEnabled()
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(app_module, "Database", lambda _: Database(database_path))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    monkeypatch.setattr(app_module.PersonaLibrary, "exec", save_and_use)
    monkeypatch.setattr(app_module.QInputDialog, "getText", lambda *args, **kwargs: ("Mentora", True))
    monkeypatch.setattr(
        app_module.QInputDialog, "getItem", lambda *args, **kwargs: ("modelo-da-persona", True),
    )
    window = app_module.MainWindow()
    try:
        window.create_chat("Original", fast_mode=True)
        original_id = window.chat_id
        window.model_combo.setCurrentText("outro-modelo")
        window.system_edit.setPlainText("Explique com exemplos.")
        window.temperature_edit.setValue(0.4)
        window.open_persona_library()

        assert window.chat_id != original_id
        chat = window.database.get_chat(window.chat_id)
        assert chat["title"] == "Mentora"
        assert chat["model"] == "modelo-da-persona"
        assert chat["system_prompt"] == "Explique com exemplos."
        assert chat["temperature"] == 0.4
        assert chat["fast_mode"] == 1
        assert window.database.list_messages(window.chat_id) == []
        assert window.database.get_chat(original_id)["title"] == "Original"
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()

    reopened = Database(database_path)
    try:
        assert reopened.list_persona_templates()[0]["name"] == "Mentora"
    finally:
        reopened.close()


def test_missing_preferred_model_opens_manager_and_retries(monkeypatch):
    from PySide6.QtWidgets import QWidget

    app = QApplication.instance() or QApplication([])
    template = {"name": "Mentora", "settings": {"model": "modelo:2b"}}
    calls = []

    def choose_manager(notice):
        button = next(button for button in notice.buttons() if button.text() == "Gerenciar modelos")
        notice.show()
        button.click()

    def open_model_manager(*, preferred_model):
        calls.append(("gerenciar", preferred_model))
        return [preferred_model]

    window = QWidget()
    window.installed_models = []
    window.open_model_manager = open_model_manager
    window.create_chat = lambda title, **settings: calls.append((title, settings))
    monkeypatch.setattr(app_module.QMessageBox, "exec", choose_manager)
    app_module.MainWindow.create_chat_from_persona(window, template)
    assert calls == [("gerenciar", "modelo:2b"), ("Mentora", {"model": "modelo:2b"})]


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
                yield "thinking", "Precisa ser isso isso. " * 5
                return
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
        assert window.fast_mode_checkbox.isChecked()
        window.input_edit.setPlainText("Oi")
        window.send_message()
        wait_for_response(app, window)

        assert think_options == [False]
        assert window.database.list_messages(window.chat_id)[-1]["content"] == (
            "Oi! Como você está?"
        )

        window.fast_mode_checkbox.setChecked(False)
        assert window.database.get_chat(window.chat_id)["fast_mode"] == 0
        window.input_edit.setPlainText("Tudo bem?")
        window.send_message()
        wait_for_response(app, window)

        assert think_options == [False, None, False]
        messages = window.database.list_messages(window.chat_id)
        assert [message["role"] for message in messages] == ["user", "assistant", "user", "assistant"]
        assert messages[-1]["content"] == "Oi! Como você está?"
        assert messages[-1]["thinking"] == ""
        assert not messages[-1]["interrupted"]
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_welcome_guides_model_setup_and_opens_first_chat(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        models = []

        def list_models(self):
            if self.models is None:
                raise app_module.OllamaError("Ollama indisponível.")
            return self.models.copy()

    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "welcome.sqlite"))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    window = app_module.MainWindow()
    try:
        assert window.welcome_title.text() == "Baixe seu primeiro modelo"
        assert window.chat_panel.isHidden()
        window.ollama.models = None
        window.load_models()
        assert window.welcome_title.text() == "Conecte o Ollama"
        window.ollama.models = ["qwen3.5:2b"]
        window.load_models()
        assert window.welcome_action.text() == "Criar conversa"
        window.welcome_action.click()
        assert window.welcome_panel.isHidden()
        assert not window.chat_panel.isHidden()
        assert window.database.get_chat(window.chat_id)["model"] == "qwen3.5:2b"
        monkeypatch.setattr(
            app_module.QMessageBox, "question",
            lambda *args: app_module.QMessageBox.StandardButton.Yes,
        )
        window.delete_chat()
        assert window.chat_panel.isHidden()
        assert not window.welcome_panel.isHidden()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_simple_mode_keeps_chat_controls_and_hides_advanced_tools(
    tmp_path,
    monkeypatch,
):
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        def list_models(self):
            return ["qwen3.5:2b"]

    monkeypatch.setattr(
        app_module,
        "Database",
        lambda path: Database(tmp_path / "simple-mode.sqlite3"),
    )
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    window = app_module.MainWindow()
    try:
        assert not window.simple_mode
        assert window.persona_panel.isHidden()
        window.welcome_action.click()
        window.persona_toggle.click()
        assert not window.persona_panel.isHidden()
        window.chat_search.setText("stale filter")
        window.simple_mode_button.click()

        assert window.simple_mode
        assert window.database.get_simple_mode()
        assert window.persona_panel.isHidden()
        assert window.message_search_panel.isHidden()
        assert not window.thinking_panel.isHidden()
        assert not window.thinking_toggle.isHidden()
        assert window.thinking_edit.isHidden()
        assert window.chat_search.isHidden()
        assert window.favorite_chat_button.isHidden()
        assert window.stop_speech_button.isHidden()
        assert window.chat_search.text() == ""
        assert not window.new_chat_button.isHidden()
        assert not window.chat_list.isHidden()
        assert not window.model_combo.isHidden()
        assert not window.messages_edit.isHidden()
        assert not window.input_edit.isHidden()
        assert not window.send_button.isHidden()

        window.simple_mode_button.click()
        assert not window.simple_mode
        assert not window.database.get_simple_mode()
        assert not window.persona_panel.isHidden()
        assert not window.message_search_panel.isHidden()
        assert not window.thinking_panel.isHidden()
        assert window.stop_speech_button.isHidden()
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_appearance_previews_and_cancels_or_saves_settings(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        def list_models(self):
            return ["modelo"]

    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "appearance.sqlite3"))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    window = app_module.MainWindow()

    wallpaper = tmp_path / "wallpaper.png"
    pixmap = QPixmap(20, 10)
    pixmap.fill(QColor("red"))
    assert pixmap.save(str(wallpaper))
    initial = window.database.get_appearance_settings()

    def preview(dialog):
        dialog.theme.setCurrentIndex(dialog.theme.findData("forest"))
        dialog.set_accent(QColor("#ffffbb"))
        dialog.font_family.setCurrentIndex(1)
        dialog.font_size.setValue(21)
        dialog.sidebar_position.setCurrentIndex(dialog.sidebar_position.findData("right"))
        dialog.density.setCurrentIndex(dialog.density.findData("compact"))
        dialog.background_path.setText(str(wallpaper))
        dialog.background_mode.setCurrentIndex(dialog.background_mode.findData("cover"))
        dialog.background_opacity.setValue(35)
        assert "#172620" in window.styleSheet()
        assert "color: #000000" in window.styleSheet()
        assert window.messages_edit.font().family() == dialog.font_family.currentData()
        assert window.messages_edit.font().pointSize() == 21
        assert window.columns.direction() == QBoxLayout.Direction.RightToLeft
        assert window.input_edit.height() == 72
        assert not window.root_widget.background.isNull()
        assert window.root_widget.background_mode == "cover"
        assert window.root_widget.background_opacity == 0.35
        assert window.database.get_appearance_settings() == initial

    def cancel(dialog):
        preview(dialog)
        dialog.reject()
        return dialog.result()

    def save(dialog):
        preview(dialog)
        dialog.accept()
        return dialog.result()

    def reset(dialog):
        buttons = dialog.findChild(QDialogButtonBox)
        reset_button = next(button for button in buttons.buttons() if button.text() == "Restaurar padrões")
        reset_button.click()
        assert dialog.values() == initial
        assert window.messages_edit.font().pointSize() == 14
        assert window.root_widget.background.isNull()
        dialog.accept()
        return dialog.result()

    try:
        monkeypatch.setattr(app_module.AppearanceDialog, "exec", cancel)
        window.open_appearance_settings()
        assert window.database.get_appearance_settings() == initial
        assert window.columns.direction() == QBoxLayout.Direction.LeftToRight
        assert window.root_widget.background.isNull()

        monkeypatch.setattr(app_module.AppearanceDialog, "exec", save)
        window.open_appearance_settings()
        assert window.database.get_appearance_settings()["theme"] == "forest"
        assert window.database.get_appearance_settings()["accent_color"] == "#ffffbb"
        assert window.database.get_appearance_settings()["background_opacity"] == "35"
        assert window.columns.direction() == QBoxLayout.Direction.RightToLeft

        monkeypatch.setattr(app_module.AppearanceDialog, "exec", reset)
        window.open_appearance_settings()
        assert window.database.get_appearance_settings() == initial
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_branch_from_old_response_preserves_source_and_attachments(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class FakeOllama:
        def list_models(self):
            return ["modelo-disponível"]

    monkeypatch.setattr(app_module, "Database", lambda _: Database(tmp_path / "branches.sqlite3"))
    monkeypatch.setattr(app_module, "OllamaClient", FakeOllama)
    window = app_module.MainWindow()
    try:
        attachment = tmp_path / "mapa.png"
        assert QImage(8, 8, QImage.Format.Format_RGB32).save(str(attachment))
        db = window.database
        source = db.create_chat("Exploração", "modelo-ausente", "Explique com exemplos.", temperature=0.4)
        first_id = db.add_message(source, "user", "Analise este mapa.", [str(attachment)])
        response_id = db.add_message(source, "assistant", "Vejo duas rotas.", thinking="Raciocínio")
        db.add_message(source, "user", "Vamos pela primeira.")
        window.load_chats()
        url = QUrl(f"chat-action://{window.message_action_token}/branch/{response_id}")

        window.input_edit.setPlainText("Rascunho")
        window.handle_message_action(url)
        assert window.chat_id == source and window.input_edit.toPlainText() == "Rascunho"
        assert len(db.list_chats()) == 1
        window.input_edit.clear()
        window.handle_message_action(url)

        branch_id = window.chat_id
        assert branch_id != source and window.worker_thread is None
        assert window.model_combo.currentIndex() == -1
        assert "modelo-ausente" in window.status_label.text()
        copied = db.get_chat(branch_id)
        assert copied["title"] == "Ramificação de: Exploração"
        assert copied["model"] == "modelo-ausente"
        assert copied["system_prompt"] == "Explique com exemplos."
        assert copied["temperature"] == 0.4
        messages = db.list_messages(branch_id)
        assert [message["content"] for message in messages] == ["Analise este mapa.", "Vejo duas rotas."]
        assert messages[0]["id"] != first_id
        assert json.loads(messages[0]["image_paths"]) == [str(attachment)]
        assert messages[1]["thinking"] == "Raciocínio"
        assert len(db.list_messages(source)) == 3
        db.delete_chat(source)
        assert len(db.list_messages(branch_id)) == 2 and attachment.exists()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_pinned_response_navigation_and_reopen(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "pins.sqlite3"
    monkeypatch.setattr(app_module, "Database", lambda _: Database(path))
    monkeypatch.setattr(app_module.OllamaClient, "list_models", lambda _: ["local"])
    window = app_module.MainWindow()
    try:
        db = window.database
        chat = db.create_chat("Notas", "local", "", temperature=0.4)
        db.add_message(chat, "user", "Pergunta")
        mid = db.add_message(chat, "assistant", "Minha resposta")
        db.add_message(chat, "user", "Outra pergunta")
        window.load_chats()
        url = QUrl(f"chat-action://{window.message_action_token}/toggle-pin/{mid}")
        window.handle_message_action(url)
        reopened = Database(path)
        assert reopened.list_messages(chat)[1]["pinned"]
        reopened.close()
        window.populate_pins()
        action, = window.pins_menu.actions()
        assert action.text() == "Minha resposta"
        action.trigger()
        assert window.messages_edit.textCursor().block().text().startswith("IA")
        window.handle_message_action(url)
        window.populate_pins()
        assert not window.pins_menu.actions()[0].isEnabled()
    finally:
        window.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux chat menu")
def test_hidden_chat_stays_out_of_search_and_can_be_restored_after_reopen(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(app_module.OllamaClient, "list_models", lambda _: ["local"])
    window = app_module.MainWindow()
    try:
        window.create_chat("Projeto ocultável")
        chat_id = window.chat_id
        window.database.add_message(chat_id, "user", "trecho exclusivo")
        with window.database.connection as db:
            db.execute("INSERT INTO chat_tags VALUES (?, ?)", (chat_id, "pessoal"))
        window.input_edit.setPlainText("Rascunho preservado")
        window.hide_chat_action.trigger()
        assert window.chat_id is None
        assert window.chat_list.count() == 0
        assert not window.hide_chat_action.isEnabled()
        assert window.tag_filter.findData("pessoal") == -1
        window.chat_search.setText("trecho exclusivo")
        assert window.chat_list.count() == 0
    finally:
        window.close()

    window = app_module.MainWindow(initial_chat_id=chat_id)
    try:
        assert window.chat_id is None
        assert window.chat_list.count() == 0
        titles = []

        def restore_from_dialog():
            dialog = app.activeModalWidget()
            items = dialog.findChild(QListWidget)
            buttons = dialog.findChild(QDialogButtonBox)
            titles.extend(items.item(row).text() for row in range(items.count()))
            for button in buttons.buttons():
                if buttons.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole:
                    button.click()
                    return
            dialog.reject()

        QTimer.singleShot(0, restore_from_dialog)
        window.open_hidden_chats()
        assert titles == ["Projeto ocultável"]
        assert window.chat_list.count() == 1
        assert window.chat_id == chat_id
        assert window.tag_filter.findData("pessoal") != -1
        assert window.input_edit.toPlainText() == "Rascunho preservado"
        assert "trecho exclusivo" in window.messages_edit.toPlainText()
        assert window.database.list_chats(hidden=True) == []
    finally:
        window.close()
