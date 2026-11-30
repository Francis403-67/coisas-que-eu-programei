import json
import sqlite3
from pathlib import Path


DEFAULT_APPEARANCE_SETTINGS = {
    "theme": "system",
    "accent_color": "#4f46e5",
    "font_size": "14",
    "background_image": "",
}


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._create_tables()

    def close(self):
        self.connection.close()

    def _create_tables(self):
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                model TEXT NOT NULL,
                system_prompt TEXT NOT NULL DEFAULT '',
                temperature REAL NOT NULL DEFAULT 0.7,
                icon_path TEXT NOT NULL DEFAULT '',
                fast_mode INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
                content TEXT NOT NULL,
                image_paths TEXT NOT NULL DEFAULT '[]',
                thinking TEXT NOT NULL DEFAULT '',
                interrupted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(chats)")
        }
        if "icon_path" not in columns:
            self.connection.execute(
                "ALTER TABLE chats ADD COLUMN icon_path TEXT NOT NULL DEFAULT ''"
            )
        if "fast_mode" not in columns:
            self.connection.execute(
                "ALTER TABLE chats ADD COLUMN fast_mode INTEGER NOT NULL DEFAULT 0"
            )
        message_columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(messages)")
        }
        if "image_paths" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN image_paths TEXT NOT NULL DEFAULT '[]'"
            )
        if "thinking" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN thinking TEXT NOT NULL DEFAULT ''"
            )
        if "interrupted" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN interrupted INTEGER NOT NULL DEFAULT 0"
            )
        self.connection.commit()

    def get_appearance_settings(self) -> dict[str, str]:
        settings = DEFAULT_APPEARANCE_SETTINGS.copy()
        rows = self.connection.execute(
            """
            SELECT key, value FROM settings
            WHERE key IN ('theme', 'accent_color', 'font_size', 'background_image')
            """
        )
        settings.update({row["key"]: row["value"] for row in rows})
        if settings["theme"] not in {"system", "light", "dark"}:
            settings["theme"] = DEFAULT_APPEARANCE_SETTINGS["theme"]
        try:
            font_size = int(settings["font_size"])
        except ValueError:
            font_size = int(DEFAULT_APPEARANCE_SETTINGS["font_size"])
        settings["font_size"] = str(min(24, max(10, font_size)))
        return settings

    def save_appearance_settings(
        self,
        theme: str,
        accent_color: str,
        font_size: int,
        background_image: str,
    ):
        if theme not in {"system", "light", "dark"}:
            raise ValueError(f"Tema desconhecido: {theme}")
        if not 10 <= font_size <= 24:
            raise ValueError("O tamanho da fonte deve estar entre 10 e 24.")
        values = {
            "theme": theme,
            "accent_color": accent_color,
            "font_size": str(font_size),
            "background_image": background_image,
        }
        self.connection.executemany(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            values.items(),
        )
        self.connection.commit()

    def create_chat(
        self,
        title: str,
        model: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        icon_path: str = "",
        fast_mode: bool = False,
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO chats (
                title, model, system_prompt, temperature, icon_path, fast_mode
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (title, model, system_prompt, temperature, icon_path, fast_mode),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def list_chats(self) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT * FROM chats ORDER BY updated_at DESC, id DESC"
            )
        )

    def get_chat(self, chat_id: int) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT * FROM chats WHERE id = ?", (chat_id,)
        ).fetchone()

    def update_chat(
        self,
        chat_id: int,
        title: str,
        model: str,
        system_prompt: str,
        temperature: float,
        icon_path: str = "",
        fast_mode: bool = False,
    ):
        self.connection.execute(
            """
            UPDATE chats
            SET title = ?, model = ?, system_prompt = ?, temperature = ?, icon_path = ?,
                fast_mode = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (title, model, system_prompt, temperature, icon_path, fast_mode, chat_id),
        )
        self.connection.commit()

    def delete_chat(self, chat_id: int):
        self.connection.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        self.connection.commit()

    def add_message(
        self,
        chat_id: int,
        role: str,
        content: str,
        image_paths: list[str] | None = None,
        thinking: str = "",
        interrupted: bool = False,
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO messages (
                chat_id, role, content, image_paths, thinking, interrupted
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                chat_id,
                role,
                content,
                json.dumps(image_paths or []),
                thinking,
                interrupted,
            ),
        )
        self.connection.execute(
            "UPDATE chats SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (chat_id,),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def delete_last_assistant_message(self, chat_id: int) -> bool:
        message = self.connection.execute(
            """
            SELECT id FROM messages
            WHERE chat_id = ? AND role = 'assistant'
            ORDER BY id DESC LIMIT 1
            """,
            (chat_id,),
        ).fetchone()
        if message is None:
            return False
        self.connection.execute("DELETE FROM messages WHERE id = ?", (message["id"],))
        self.connection.execute(
            "UPDATE chats SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (chat_id,),
        )
        self.connection.commit()
        return True

    def list_messages(self, chat_id: int) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT * FROM messages WHERE chat_id = ? ORDER BY id",
                (chat_id,),
            )
        )
