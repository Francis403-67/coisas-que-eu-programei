from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from chat_local import app as ui
from chat_local.appearance import AppearanceRoot, ThemedDialog
from chat_local.database import Database
from chat_local.guardian import POLICY
from chat_local.mascot import MascotDialog, official_persona
from chat_local.mascot_model import DURATIONS, MODEL_PATH, NAME, PERSONALITY, PORTRAIT_PATH, STATES, MascotSettings, bundled_model, load_model
from chat_local.mascot_view import MascotGL, MascotView, pose
from chat_local.personas import PersonaLibrary


@pytest.fixture
def qt():
    app = QApplication.instance() or QApplication([])
    yield app
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_original_glb_and_static_portrait():
    mesh = bundled_model()
    assert MODEL_PATH.read_bytes()[:4] == b"glTF"
    assert (mesh.parts, mesh.triangles) == (151, 42556)
    assert {group for group, _, _ in mesh.draws} == {
        "body", "head", "eyes", "E_arm", "D_arm", "E_forearm", "D_forearm",
    }
    assert sum(count for _, _, count in mesh.draws) == 3 * mesh.triangles
    assert len(mesh.vertices) == 3 * mesh.triangles * 40
    assert PORTRAIT_PATH.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.parametrize("sample", [None, b"glTF", b"not a model"])
def test_missing_or_corrupt_glb_is_reported(tmp_path, sample):
    model = tmp_path / "broken.glb"
    if sample is not None:
        model.write_bytes(sample)
    with pytest.raises(ValueError, match="missing or invalid"):
        load_model(model)


def test_settings_persist_and_validate(tmp_path):
    path = tmp_path / "settings.sqlite"
    settings = MascotSettings(False, False, 184, "left", "2d", 15, True)
    db = Database(path)
    assert db.get_mascot_settings() == MascotSettings()
    db.save_mascot_settings(settings)
    db.close()
    db = Database(path)
    assert db.get_mascot_settings() == settings
    db.connection.execute("UPDATE settings SET value=? WHERE key='persona67_mascot'", ('{"fps": 20, "size": true}',))
    assert db.get_mascot_settings() == MascotSettings()
    db.close()


@pytest.mark.parametrize("state", STATES)
def test_pose_changes_for_every_animation(state):
    start = pose(state, 0.)
    assert any(pose(state, t) != start for t in (.24, .5, 1., 1.15))
    if state == "blink":
        assert pose(state, .3)["blink"] < .2
    if state in ("wave", "greet", "dance", "celebrate"):
        assert pose(state, .9)["right"] > 45
    if state == "tilt":
        assert pose(state, 1.)["head"] > 10


def test_static_fallback_in_offscreen_qt(qt):
    view = MascotView()
    view.show()
    assert not view.image.pixmap().isNull()
    assert view.stack.currentWidget() is view.image
    assert not view.timer.isActive()
    view.apply(replace(view.settings, size=184, fps=15))
    assert (view.width(), view.height()) == (184, 184)
    assert view.timer.interval() == 67
    view.close()
    view.deleteLater()


def test_3d_backdrop_uses_current_surface_theme(qt):
    root = AppearanceRoot()
    wrapper = QWidget(root)
    viewer = QWidget(wrapper)
    root.background_color = QColor("#1f2329")
    assert MascotGL.backdrop_color(viewer) == QColor("#1f2329")
    root.background_color = QColor("#ede1ca")
    assert MascotGL.backdrop_color(viewer) == QColor("#ede1ca")

    dialog = ThemedDialog(root)
    dialog.background_layer.background_color = QColor("#111827")
    child = QWidget(dialog)
    assert MascotGL.backdrop_color(child) == QColor("#111827")
    root.deleteLater()


def test_render_failure_and_resource_release(qt, monkeypatch):
    from chat_local import mascot_view

    class TestView(QWidget):
        failed = Signal()
        activated = Signal()

        def __init__(self, mesh, parent):
            super().__init__(parent)
            self.ready = True
            self.released = False

        def release(self):
            self.released = True

    monkeypatch.setattr(mascot_view, "MascotGL", TestView)
    monkeypatch.setattr(MascotView, "wants_3d", lambda view: not view.unavailable)
    ready = Future()
    ready.set_result(object())
    view = MascotView(model_source=lambda: ready)
    view.show()
    graphics = view.viewer
    assert graphics.ready
    assert view.timer.isActive()
    view.setWindowState(Qt.WindowState.WindowMinimized)
    assert not view.timer.isActive()
    view.setWindowState(Qt.WindowState.WindowNoState)
    view.show()
    assert view.timer.isActive()
    view.hide()
    assert not view.timer.isActive()
    view.show()
    graphics.failed.emit()
    qt.processEvents()
    assert graphics.released
    assert view.viewer is None and view.stack.currentWidget() is view.image
    assert not view.timer.isActive()
    view.close()
    view.deleteLater()

    broken = Future()
    broken.set_exception(ValueError("invalid glb"))
    view = MascotView(model_source=lambda: broken)
    view.show()
    assert view.unavailable and not view.image.pixmap().isNull()
    view.close()
    view.deleteLater()


class OllamaStub:
    def __init__(self):
        self.answer = "Olá, posso ajudar com tecnologia e jogos."
        self.requests = []
        self.failure = False

    def list_models(self):
        return ["local"]

    def stream_chat_events(self, model, messages, *_args, **_kwargs):
        self.requests.append((model, messages))
        if self.failure:
            raise ui.OllamaError("Conexão indisponível")
        yield "content", self.answer

    def cancel_current_request(self):
        pass


def wait_for_reply(window):
    for _ in range(250):
        QTest.qWait(10)
        if window.worker_thread is None:
            return
    pytest.fail("reply did not finish")


def test_mascot_state_visibility_persona_ollama_and_guardian(qt, monkeypatch, tmp_path):
    client = OllamaStub()
    monkeypatch.setattr(ui, "OllamaClient", lambda: client)
    monkeypatch.setattr(ui, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *_: None)
    window = ui.MainWindow()
    window.show()
    try:
        controller = window.mascot
        home = controller.views["welcome"][0]
        chat = controller.views["chat"][0]
        assert home.isHidden() and chat.isHidden()
        assert home.state == "greet"
        library = PersonaLibrary(window, window.database, "", None, ["local"])
        assert library.templates.count() == 0
        library.deleteLater()
        controller.hide()
        assert home.isHidden() and window.database.get_mascot_settings().visible is False
        controller.apply(replace(controller.settings, visible=True, chat=True, position="left", view="2d"))
        assert home.isVisible()
        assert not home.timer.isActive()
        library = PersonaLibrary(window, window.database, "", None, ["local"])
        try:
            library.templates.setCurrentRow(library.templates.count()-1)
            template = library.selected_template()
            assert template["official"] and template["name"] == NAME
            assert not library.manage.isEnabled()
        finally:
            library.deleteLater()
        controller.converse()
        assert window.title_edit.text() == NAME and chat.isVisible()
        assert window.system_edit.toPlainText() == PERSONALITY
        assert Path(window.icon_path) == PORTRAIT_PATH
        assert not client.requests
        window.input_edit.setPlainText("Fale sobre jogos")
        window.send_message()
        assert chat.state == "thinking"
        wait_for_reply(window)
        assert chat.state == "celebrate" and chat.deadline is not None and DURATIONS["celebrate"] > 0
        assert client.requests[0][0] == "local"
        system = client.requests[0][1][0]["content"]
        assert system.startswith(POLICY) and PERSONALITY in system
        client.answer = "Eu vou te matar."
        window.input_edit.setPlainText("Agora fale sobre programação.")
        window.send_message()
        wait_for_reply(window)
        assert len(client.requests) == 3
        assert chat.state == "idle"
        assert window.database.guardian_statistics()["blocked"] == 1
        client.failure = True
        window.input_edit.setPlainText("Teste da conexão")
        window.send_message()
        wait_for_reply(window)
        assert chat.state == "tilt"
    finally:
        window.close()
        window.deleteLater()


def test_mascot_configuration_dialog(qt):
    original = replace(MascotSettings(), position="left", animated=False, fps=15)
    dialog = MascotDialog(None, original)
    dialog.show()
    try:
        assert dialog.settings() == original
        assert not dialog.play.isEnabled()
        dialog.load(MascotSettings())
        assert dialog.settings() == MascotSettings()
        assert official_persona("test")["settings"]["model"] == "test"
    finally:
        dialog.preview.release_graphics()
        dialog.close()
        dialog.deleteLater()


def test_download_enters_loading_then_celebrates(qt, monkeypatch, tmp_path):
    from chat_local.model_manager import ModelManagerDialog

    class Transfers(OllamaStub):
        def list_model_details(self):
            return [("local", 1024)]

        def pull_model(self, name):
            assert name == "local"
            yield {"status": "success"}

    client = Transfers()
    monkeypatch.setattr(ui, "OllamaClient", lambda: client)
    monkeypatch.setattr(ui, "data_directory", lambda: tmp_path)
    window = ui.MainWindow()
    dialog = ModelManagerDialog(window, client)

    def wait_for_task():
        for _ in range(150):
            if dialog.task is None:
                return
            QTest.qWait(10)
        pytest.fail("model manager task did not finish")

    try:
        assert dialog.mascot_view.state == "loading"
        wait_for_task()
        outcomes = []
        dialog.mascot_activity.connect(outcomes.append)
        dialog.start_task("local")
        assert dialog.mascot_view.state == "loading"
        wait_for_task()
        assert dialog.mascot_view.state == "celebrate"
        assert outcomes == ["celebrate"]
    finally:
        dialog.reject()
        dialog.deleteLater()
        window.close()
        window.deleteLater()
