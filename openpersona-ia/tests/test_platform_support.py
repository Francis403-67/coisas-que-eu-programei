import ctypes
import sys

import pytest

from chat_local import platform_support as platform
from chat_local.backup import BACKUP_FORMAT, import_backup
from chat_local.database import Database
from chat_local import windows_vram


def test_data_directory_keeps_linux_history_and_uses_windows_local_data(tmp_path, monkeypatch):
    monkeypatch.setattr(platform.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    assert platform.data_directory() == tmp_path / ".local/share/chat-local"
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    local_data = tmp_path / "AppData Local"
    monkeypatch.setattr(platform.QStandardPaths, "writableLocation", lambda _: str(local_data))
    with_database = Database(platform.data_directory() / "chat-local.sqlite3")
    try:
        assert with_database.path == local_data / "OPENpersona.ia/chat-local.sqlite3"
        assert with_database.create_chat("日本語", "local")
    finally:
        with_database.close()


def test_windows_shortcuts_use_interpreter_or_frozen_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    calls = []
    monkeypatch.setattr(platform, "write_windows_shortcut", lambda *args, **kwargs: calls.append((args, kwargs)))
    interpreter = tmp_path / "Python - João" / "python.exe"
    monkeypatch.setattr(sys, "executable", str(interpreter))
    path = platform.write_chat_shortcut(tmp_path, "CON", 7)
    assert path.name == "OPENpersona-CON.lnk"
    assert calls[-1] == ((path, interpreter, ["-m", "chat_local.app", "--chat-id", "7"]),
                         {"icon": platform.windows_app_icon()})
    executable = tmp_path / "OPENpersona.ia.exe"
    monkeypatch.setattr(sys, "executable", str(executable))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    path = platform.write_chat_shortcut(tmp_path, "Conversa: 日本語", 8)
    assert path.name == "Conversa- 日本語.lnk"
    assert calls[-1] == ((path, executable, ["--chat-id", "8"]), {"icon": platform.windows_app_icon()})


def test_windows_app_shortcut_uses_pythonw_and_the_op_logo(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "get_desktop_directory", lambda: tmp_path)
    calls = []
    monkeypatch.setattr(platform, "write_windows_shortcut", lambda *args, **kwargs: calls.append((args, kwargs)))
    pythonw = tmp_path / "pythonw.exe"
    pythonw.touch()
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    shortcut = platform.write_windows_app_shortcut()
    icon = platform.windows_app_icon()
    assert icon.read_bytes().startswith(b"\x00\x00\x01\x00")
    assert shortcut.name == "OPENpersona.ia.lnk"
    assert calls[-1] == ((shortcut, pythonw, ["-m", "chat_local.app"]), {"icon": icon})


def test_windows_vram_counts_only_valid_adapter_readings(monkeypatch):
    def assign(pointer, value):
        pointer._obj.value = value

    def open_query(_, data, query):
        assign(query, 1)
        return 0

    def add_counter(query, path, data, counter):
        assert path == r"\GPU Adapter Memory(*)\Dedicated Usage"
        assign(counter, 2)
        return 0

    entries = (windows_vram._Item * 4)(
        ("adapter-a", (0, 512)), ("adapter-b", (1, 768)),
        ("_Total", (0, 1280)), ("unavailable", (6, 1000)),
    )

    def format_counter(counter, flags, size, count, buffer):
        if buffer is None:
            assign(size, ctypes.sizeof(entries))
            return windows_vram._MORE_DATA
        assign(count, len(entries))
        ctypes.memmove(buffer, entries, ctypes.sizeof(entries))
        return 0

    closed = []
    api = type("Pdh", (), {})()
    api.PdhOpenQueryW = open_query
    api.PdhAddEnglishCounterW = add_counter
    api.PdhCollectQueryData = lambda _: 0
    api.PdhGetFormattedCounterArrayW = format_counter
    api.PdhCloseQuery = lambda query: closed.append(query.value) or 0
    monkeypatch.setattr(windows_vram.ctypes, "WinDLL", lambda *args, **kwargs: api, raising=False)
    query = windows_vram.WindowsVramQuery()
    assert query.read() == 1280
    query.close()
    assert query.read() is None and closed == [1]


def test_speech_prefers_windows_engines_and_preserves_linux_order(monkeypatch):
    engines = ["mock", "speechd", "sapi", "winrt"]
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    assert platform.speech_engine_order(engines) == ["winrt", "sapi", "speechd"]
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    assert platform.speech_engine_order(engines) == ["speechd", "sapi", "winrt"]


def test_backup_restores_linux_attachment_name_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr("chat_local.backup.is_windows", lambda: True)
    database = Database(tmp_path / "chat.sqlite3")
    payload = {
        "format": BACKUP_FORMAT, "version": 1,
        "chats": [{
            "title": "Conversa", "model": "local", "system_prompt": "", "temperature": 0.7,
            "messages": [{
                "role": "user", "content": "Imagem",
                "images": [{"name": "Fotos/análise:1?.png", "data": "dGVzdGU="}],
            }],
        }],
    }
    try:
        assert import_backup(database, payload, tmp_path / "attachments") == 1
        restored, = (tmp_path / "attachments").iterdir()
        assert restored.name.endswith("_análise-1-.png")
        assert restored.read_bytes() == b"teste"
    finally:
        database.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Windows Shell")
def test_windows_shell_creates_a_real_shortcut(tmp_path):
    path = platform.write_chat_shortcut(tmp_path, "Conversa - João", 7)
    assert path.suffix == ".lnk"
    assert path.read_bytes().startswith(b"L\x00\x00\x00")
