import pytest

from chat_local.database import Database


def test_create_chat_and_messages(tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    chat_id = database.create_chat("Assistente", "qwen3.5:2b", "Responda em portugues")

    database.add_message(chat_id, "user", "Ola", ["/tmp/foto.png"])
    database.add_message(
        chat_id,
        "assistant",
        "Oi",
        thinking="Vou responder.",
        interrupted=True,
    )

    chat = database.get_chat(chat_id)
    messages = database.list_messages(chat_id)

    assert chat["title"] == "Assistente"
    assert chat["system_prompt"] == "Responda em portugues"
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["image_paths"] == '["/tmp/foto.png"]'
    assert messages[1]["thinking"] == "Vou responder."
    assert messages[1]["interrupted"] == 1
    database.close()


def test_update_and_delete_chat(tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    chat_id = database.create_chat(
        "Antigo",
        "qwen3.5:2b",
        icon_path="/tmp/antigo.png",
        fast_mode=True,
    )
    database.update_chat(
        chat_id,
        "Novo",
        "qwen3.5:4b",
        "Sistema",
        0.3,
        "/tmp/novo.png",
        True,
    )

    assert database.get_chat(chat_id)["title"] == "Novo"
    assert database.get_chat(chat_id)["model"] == "qwen3.5:4b"
    assert database.get_chat(chat_id)["icon_path"] == "/tmp/novo.png"
    assert database.get_chat(chat_id)["fast_mode"] == 1

    database.delete_chat(chat_id)
    assert database.get_chat(chat_id) is None
    database.close()


def test_add_icon_column_to_existing_database(tmp_path):
    import sqlite3

    path = tmp_path / "existing.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            model TEXT NOT NULL,
            system_prompt TEXT NOT NULL DEFAULT '',
            temperature REAL NOT NULL DEFAULT 0.7,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            image_paths TEXT NOT NULL DEFAULT '[]',
            thinking TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        "INSERT INTO chats (title, model) VALUES ('Antigo', 'qwen3.5:2b')"
    )
    connection.execute(
        "INSERT INTO messages (chat_id, role, content) VALUES (1, 'user', 'mensagem antiga')"
    )
    connection.commit()
    connection.close()

    database = Database(path)
    assert database.get_chat(1)["icon_path"] == ""
    assert database.get_chat(1)["fast_mode"] == 0
    assert database.get_chat(1)["block_repetitive_thinking"] == 1
    assert database.list_chats(hidden=False)[0]["id"] == 1
    assert database.list_messages(1)[0]["image_paths"] == "[]"
    assert database.list_messages(1)[0]["thinking"] == ""
    assert database.list_messages(1)[0]["interrupted"] == 0
    assert database.list_context_messages(1)[0]["content"] == "mensagem antiga"
    database.reset_chat_context(1)
    assert database.list_context_messages(1) == []
    assert database.list_messages(1)[0]["content"] == "mensagem antiga"
    assert database.delete_messages(1, 1, "all") == []
    assert database.list_messages(1) == []
    database.close()


def test_delete_last_assistant_message(tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    chat_id = database.create_chat("Conversa", "qwen3.5:2b")
    database.add_message(chat_id, "user", "Olá")
    database.add_message(chat_id, "assistant", "Resposta antiga")

    assert database.delete_last_assistant_message(chat_id)
    assert [message["role"] for message in database.list_messages(chat_id)] == ["user"]
    assert not database.delete_last_assistant_message(chat_id)
    database.close()


def test_appearance_settings_defaults_and_persistence(tmp_path):
    database_path = tmp_path / "settings.sqlite3"
    database = Database(database_path)

    assert database.get_appearance_settings() == {
        "theme": "system",
        "accent_color": "#4f46e5",
        "font_size": "14",
        "background_image": "",
        "font_family": "",
        "density": "comfortable",
        "sidebar_position": "left",
        "background_mode": "stretch",
        "background_opacity": "100",
    }

    database.save_appearance_settings(
        "forest", "#22aa77", 20, "/tmp/wallpaper.png",
        font_family="Monospace", density="compact", sidebar_position="right",
        background_mode="cover", background_opacity=40,
    )
    database.close()

    reopened = Database(database_path)
    assert reopened.get_appearance_settings() == {
        "theme": "forest",
        "accent_color": "#22aa77",
        "font_size": "20",
        "background_image": "/tmp/wallpaper.png",
        "font_family": "Monospace",
        "density": "compact",
        "sidebar_position": "right",
        "background_mode": "cover",
        "background_opacity": "40",
    }
    with pytest.raises(ValueError):
        reopened.save_appearance_settings("dark", "#22aa77", 25, "")
    with pytest.raises(ValueError):
        reopened.save_appearance_settings("dark", "#22aa77", 20, "", sidebar_position="center")
    reopened.close()


def test_simple_mode_defaults_and_persists(tmp_path):
    path = tmp_path / "simple-mode.sqlite3"
    database = Database(path)
    assert not database.get_simple_mode()

    database.save_simple_mode(True)
    database.close()

    reopened = Database(path)
    assert reopened.get_simple_mode()
    reopened.save_simple_mode(False)
    assert not reopened.get_simple_mode()
    reopened.close()


def test_voice_settings_defaults_persistence_and_validation(tmp_path):
    database_path = tmp_path / "voice-settings.sqlite3"
    database = Database(database_path)

    assert database.get_voice_settings() == {
        "language": "pt_BR",
        "voice_id": "",
        "rate": "0.0",
        "pitch": "0.0",
        "volume": "1.0",
        "auto_read": "0",
    }

    database.save_voice_settings(
        "en_US",
        "en_US::English",
        0.4,
        -0.2,
        0.35,
        auto_read=True,
    )
    database.close()

    reopened = Database(database_path)
    assert reopened.get_voice_settings() == {
        "language": "en_US",
        "voice_id": "en_US::English",
        "rate": "0.4",
        "pitch": "-0.2",
        "volume": "0.35",
        "auto_read": "1",
    }
    with pytest.raises(ValueError):
        reopened.save_voice_settings("en_US", "", 1.1, 0, 1)
    reopened.close()


def test_favorite_chats_are_persisted_and_sorted_first(tmp_path):
    database = Database(tmp_path / "favorites.sqlite3")
    first_id = database.create_chat("Primeiro", "model")
    second_id = database.create_chat("Segundo", "model")

    database.set_chat_favorite(first_id, True)

    assert [chat["id"] for chat in database.list_chats()] == [first_id, second_id]
    assert database.get_chat(first_id)["is_favorite"] == 1
    database.close()
