import json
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
