import json
import sqlite3
from pathlib import Path

import pytest

from chat_local.backup import create_backup, import_backup
from chat_local.database import Database


def test_backup_round_trip_preserves_chats_messages_and_attachments(tmp_path):
    source = Database(tmp_path / "source.sqlite3")
    chat_id = source.create_chat(
        "Persona",
        "qwen3.5:2b",
        "Prompt",
        0.4,
        fast_mode=True,
        block_repetitive_thinking=False,
        is_favorite=True,
        voice_language="en_US",
        voice_id="en_US::English (US)",
    )
    icon_path = tmp_path / "icon.png"
    icon_path.write_bytes(b"icon data")
    source.update_chat(
        chat_id,
        "Persona",
        "qwen3.5:2b",
        "Prompt",
        0.4,
        str(icon_path),
        True,
        False,
        True,
        "en_US",
        "en_US::English (US)",
    )
    image_path = tmp_path / "photo.png"
    image_path.write_bytes(b"image data")
    source.add_message(chat_id, "user", "Descreva", [str(image_path)])
    source.add_message(
        chat_id,
        "assistant",
        "Uma resposta",
        thinking="Análise",
        interrupted=True,
    )
    pinned_id = source.add_message(chat_id, "assistant", "Resposta para pesquisa")
    source.set_pinned(chat_id, pinned_id, True)
    source.set_pin_note(chat_id, pinned_id, "Conferir amanhã")
    wallpaper = tmp_path / "wallpaper.png"
    wallpaper.write_bytes(b"wallpaper data")
    source.save_appearance_settings(
        "forest", "#22aa77", 19, str(wallpaper), density="compact",
        sidebar_position="right", background_mode="cover", background_opacity=50,
    )
    source.save_voice_settings("en_US", "en_US::English", -0.2, 0.2, 0.5, True)
    source.save_simple_mode(True)
    original_persona = {
        "model": "qwen3.5:2b", "system_prompt": "Prompt", "temperature": 0.4,
        "icon_path": str(icon_path), "fast_mode": True, "block_repetitive_thinking": False,
        "voice_language": "en_US", "voice_id": "en_US::English",
    }
    source.save_persona_template("Persona salva", original_persona)
    source.set_chat_hidden(chat_id, True)

    backup = json.loads(json.dumps(create_backup(source)))
    target = Database(tmp_path / "target.sqlite3")
    count = import_backup(target, backup, tmp_path / "attachments")

    assert count == 1
    imported_chat = target.list_chats()[0]
    imported_messages = target.list_messages(imported_chat["id"])
    assert imported_chat["title"] == "Persona"
    assert imported_chat["system_prompt"] == "Prompt"
    assert imported_chat["fast_mode"] == 1
    assert imported_chat["block_repetitive_thinking"] == 0
    assert imported_chat["is_favorite"] == 1
    assert target.list_chats(hidden=True)[0]["id"] == imported_chat["id"]
    assert imported_chat["voice_language"] == "en_US"
    assert imported_chat["voice_id"] == "en_US::English (US)"
    assert Path(imported_chat["icon_path"]).read_bytes() == b"icon data"
    assert imported_messages[0]["content"] == "Descreva"
    assert imported_messages[0]["image_paths"] != "[]"
    assert Path(json.loads(imported_messages[0]["image_paths"])[0]).read_bytes() == (
        b"image data"
    )
    assert imported_messages[1]["thinking"] == "Análise"
    assert imported_messages[1]["interrupted"] == 1
    assert imported_messages[2]["pinned"] == 1
    assert imported_messages[2]["pin_note"] == "Conferir amanhã"
    appearance = target.get_appearance_settings()
    restored_wallpaper = Path(appearance.pop("background_image"))
    assert restored_wallpaper != wallpaper
    assert restored_wallpaper.read_bytes() == b"wallpaper data"
    original_appearance = source.get_appearance_settings()
    original_appearance.pop("background_image")
    assert appearance == original_appearance
    assert target.get_voice_settings() == source.get_voice_settings()
    assert target.get_simple_mode()
    template = target.list_persona_templates()[0]
    assert template["name"] == "Persona salva"
    restored_icon = Path(template["settings"]["icon_path"])
    assert restored_icon != icon_path
    assert restored_icon.read_bytes() == b"icon data"
    assert template["settings"] == {**original_persona, "icon_path": str(restored_icon)}
    source.close()
    target.close()


def test_invalid_backup_is_rejected_without_writing_assets(tmp_path):
    database = Database(tmp_path / "target.sqlite3")
    backup = {
        "format": "openpersona-chat-backup",
        "version": 1,
        "chats": [
            {
                "title": "Invalid",
                "model": "qwen3.5:2b",
                "system_prompt": "",
                "temperature": 0.7,
                "icon": {
                    "name": "icon.png",
                    "data": "not-base64!",
                },
                "messages": [],
            }
        ],
    }

    with pytest.raises(ValueError, match="corrompido"):
        import_backup(database, backup, tmp_path / "attachments")

    assert database.list_chats() == []
    assert not (tmp_path / "attachments").exists()
    database.close()


def test_version_one_backup_still_imports_without_changing_preferences(tmp_path):
    source = Database(tmp_path / "source.sqlite3")
    source.create_chat("Conversa antiga", "modelo")
    backup = create_backup(source)
    source.close()
    backup["version"] = 1
    del backup["preferences"]
    del backup["persona_templates"]

    target = Database(tmp_path / "target.sqlite3")
    target.save_simple_mode(True)
    target.save_appearance_settings("dark", "#000000", 19, "")
    assert import_backup(target, backup, tmp_path / "attachments") == 1
    assert target.list_chats()[0]["title"] == "Conversa antiga"
    assert target.get_simple_mode()
    assert target.get_appearance_settings()["theme"] == "dark"
    target.close()


def test_restore_rolls_back_conversations_and_wallpaper_on_database_failure(tmp_path):
    source = Database(tmp_path / "source.sqlite3")
    source.create_chat("Conversa", "modelo")
    wallpaper = tmp_path / "source-background.png"
    wallpaper.write_bytes(b"wallpaper")
    source.save_appearance_settings("forest", "#22aa77", 20, str(wallpaper))
    backup = create_backup(source)
    source.close()

    target = Database(tmp_path / "target.sqlite3")
    target.connection.executescript("""
        CREATE TRIGGER fail_restore BEFORE INSERT ON settings
        WHEN NEW.key = 'theme' BEGIN SELECT RAISE(ABORT, 'restore failure'); END;
    """)
    assets = tmp_path / "attachments"
    with pytest.raises(sqlite3.IntegrityError, match="restore failure"):
        import_backup(target, backup, assets)
    assert target.list_chats() == []
    assert target.get_appearance_settings()["theme"] == "system"
    assert list(assets.iterdir()) == []
    target.close()
