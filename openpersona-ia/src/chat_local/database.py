import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from chat_local.adaptive import AdaptivePreferences
from chat_local.mascot_model import MascotSettings


DEFAULT_APPEARANCE_SETTINGS = {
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

APPEARANCE_OPTIONS = {
    "theme": ("system", "light", "dark", "midnight", "sepia", "forest"),
    "density": ("compact", "comfortable", "spacious"),
    "sidebar_position": ("left", "right"),
    "background_mode": ("stretch", "contain", "cover"),
}

DEFAULT_VOICE_SETTINGS = {
    "language": "pt_BR",
    "voice_id": "",
    "rate": "0",
    "pitch": "0",
    "volume": "1",
    "auto_read": "0",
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
                block_repetitive_thinking INTEGER NOT NULL DEFAULT 1,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                is_hidden INTEGER NOT NULL DEFAULT 0,
                history_revision INTEGER NOT NULL DEFAULT 0,
                voice_language TEXT NOT NULL DEFAULT '',
                voice_id TEXT NOT NULL DEFAULT '',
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
                context_reset INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_drafts (
                chat_id INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
                body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS study_review (
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                PRIMARY KEY (question, answer)
            );
            CREATE TABLE IF NOT EXISTS saved_prompts (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS prompt_tags (
                prompt_id INTEGER NOT NULL REFERENCES saved_prompts(id) ON DELETE CASCADE,
                tag TEXT NOT NULL,
                PRIMARY KEY (prompt_id, tag)
            );
            CREATE TABLE IF NOT EXISTS chat_tags (
                chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                tag TEXT NOT NULL,
                PRIMARY KEY (chat_id, tag)
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS persona_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                settings TEXT NOT NULL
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
        if "block_repetitive_thinking" not in columns:
            self.connection.execute(
                "ALTER TABLE chats "
                "ADD COLUMN block_repetitive_thinking INTEGER NOT NULL DEFAULT 1"
            )
        if "is_favorite" not in columns:
            self.connection.execute(
                "ALTER TABLE chats ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0"
            )
        if "is_hidden" not in columns:
            self.connection.execute(
                "ALTER TABLE chats ADD COLUMN is_hidden INTEGER NOT NULL DEFAULT 0"
            )
        if "history_revision" not in columns:
            self.connection.execute("ALTER TABLE chats ADD COLUMN history_revision INTEGER NOT NULL DEFAULT 0")
        if "voice_language" not in columns:
            self.connection.execute(
                "ALTER TABLE chats "
                "ADD COLUMN voice_language TEXT NOT NULL DEFAULT ''"
            )
        if "voice_id" not in columns:
            self.connection.execute(
                "ALTER TABLE chats ADD COLUMN voice_id TEXT NOT NULL DEFAULT ''"
            )
        message_columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(messages)")
        }
        if "pin_note" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN pin_note TEXT NOT NULL DEFAULT ''"
            )
        if "pinned" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
            )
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
        if "context_reset" not in message_columns:
            self.connection.execute("ALTER TABLE messages ADD COLUMN context_reset INTEGER NOT NULL DEFAULT 0")
        self.connection.execute("CREATE INDEX IF NOT EXISTS messages_chat_id ON messages(chat_id, id)")
        self.connection.execute("CREATE INDEX IF NOT EXISTS messages_context_reset ON messages(chat_id, id) WHERE context_reset = 1")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS persona_memory (
                persona_id INTEGER PRIMARY KEY REFERENCES persona_templates(id) ON DELETE CASCADE,
                body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_personas (
                chat_id INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
                persona_id INTEGER NOT NULL REFERENCES persona_templates(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS generation_history (
                id INTEGER PRIMARY KEY,
                model TEXT NOT NULL,
                first_text REAL NOT NULL,
                tokens_per_second REAL,
                vram_peak INTEGER,
                measured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS generation_history_model ON generation_history(model, id);
        """)
        for kind, source in (("chats", "chats"), ("personas", "persona_templates"), ("prompts", "saved_prompts")):
            self.connection.execute(f"""
                CREATE TABLE IF NOT EXISTS project_{kind} (
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    item_id INTEGER NOT NULL REFERENCES {source}(id) ON DELETE CASCADE,
                    PRIMARY KEY (project_id, item_id)
                )
            """)
        self.connection.commit()

    def get_appearance_settings(self) -> dict[str, str]:
        settings = DEFAULT_APPEARANCE_SETTINGS.copy()
        placeholders = ", ".join("?" for _ in settings)
        rows = self.connection.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            tuple(settings),
        )
        settings.update({row["key"]: row["value"] for row in rows})
        for key, options in APPEARANCE_OPTIONS.items():
            if settings[key] not in options:
                settings[key] = DEFAULT_APPEARANCE_SETTINGS[key]
        for key, minimum, maximum in (("font_size", 10, 24), ("background_opacity", 0, 100)):
            try:
                value = int(settings[key])
            except ValueError:
                value = int(DEFAULT_APPEARANCE_SETTINGS[key])
            settings[key] = str(min(maximum, max(minimum, value)))
        return settings

    def save_appearance_settings(
        self,
        theme: str,
        accent_color: str,
        font_size: int,
        background_image: str,
        *,
        font_family: str = "",
        density: str = "comfortable",
        sidebar_position: str = "left",
        background_mode: str = "stretch",
        background_opacity: int = 100,
    ):
        if not 10 <= font_size <= 24:
            raise ValueError("O tamanho da fonte deve estar entre 10 e 24.")
        if not 0 <= background_opacity <= 100:
            raise ValueError("A opacidade do fundo deve estar entre 0 e 100.")
        values = {
            "theme": theme,
            "accent_color": accent_color,
            "font_size": str(font_size),
            "background_image": background_image,
            "font_family": font_family,
            "density": density,
            "sidebar_position": sidebar_position,
            "background_mode": background_mode,
            "background_opacity": str(background_opacity),
        }
        for key, options in APPEARANCE_OPTIONS.items():
            if values[key] not in options:
                raise ValueError(f"Opção de aparência inválida ({key}): {values[key]}")
        with self.connection:
            self.connection.executemany(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                values.items(),
            )

    def guardian_statistics(self):
        counts = {"corrected": 0, "blocked": 0}
        for key, value in self.connection.execute(
            "SELECT key, value FROM settings WHERE key IN ('guardian_corrected', 'guardian_blocked')"
        ):
            counts[key.removeprefix("guardian_")] = int(value)
        return counts

    def record_guardian_result(self, disposition):
        if disposition not in ("corrected", "blocked"):
            return
        with self.connection:
            self.connection.execute(
                """INSERT INTO settings(key, value) VALUES (?, '1')
                   ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1""",
                ("guardian_" + disposition,),
            )

    def clear_guardian_statistics(self):
        with self.connection:
            self.connection.execute(
                "DELETE FROM settings WHERE key IN ('guardian_corrected', 'guardian_blocked')"
            )

    def get_simple_mode(self) -> bool:
        row = self.connection.execute(
            "SELECT value FROM settings WHERE key = 'simple_mode'"
        ).fetchone()
        return row is not None and row["value"] == "1"

    def save_simple_mode(self, enabled: bool):
        self.connection.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('simple_mode', ?)",
            ("1" if enabled else "0",),
        )
        self.connection.commit()

    def get_light_mode(self) -> tuple[bool, int, int]:
        values = dict(self.connection.execute(
            """
            SELECT key, value FROM settings
            WHERE key IN ('light_mode_enabled', 'light_mode_context', 'light_mode_reply')
            """
        ))
        return (
            values.get("light_mode_enabled") == "1",
            int(values.get("light_mode_context", "3072")),
            int(values.get("light_mode_reply", "256")),
        )

    def get_adaptive_preferences(self) -> AdaptivePreferences:
        row = self.connection.execute(
            "SELECT value FROM settings WHERE key = 'openpersona_adaptive'",
        ).fetchone()
        if row:
            try:
                return AdaptivePreferences.from_dict(json.loads(row[0]))
            except ValueError:
                pass
        return AdaptivePreferences()

    def get_mascot_settings(self):
        row = self.connection.execute("SELECT value FROM settings WHERE key = 'persona67_mascot'").fetchone()
        if row:
            try:
                options = json.loads(row[0])
                if isinstance(options, dict):
                    return MascotSettings.read(options)
            except ValueError:
                pass
        return MascotSettings()

    def save_mascot_settings(self, settings):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('persona67_mascot', ?)",
                (json.dumps(asdict(settings)),),
            )

    def save_adaptive_preferences(self, preferences: AdaptivePreferences):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('openpersona_adaptive', ?)",
                (json.dumps(asdict(preferences)),),
            )

    def save_light_mode(self, enabled: bool, context: int, reply: int):
        with self.connection:
            self.connection.executemany(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (
                    ("light_mode_enabled", "1" if enabled else "0"),
                    ("light_mode_context", str(context)),
                    ("light_mode_reply", str(reply)),
                ),
            )

    def get_voice_settings(self) -> dict[str, str]:
        settings = DEFAULT_VOICE_SETTINGS.copy()
        rows = self.connection.execute(
            """
            SELECT key, value FROM settings
            WHERE key IN (
                'voice_language', 'voice_id', 'voice_rate',
                'voice_pitch', 'voice_volume', 'voice_auto_read'
            )
            """
        )
        stored_settings = {row["key"]: row["value"] for row in rows}
        settings["language"] = stored_settings.get(
            "voice_language",
            settings["language"],
        )
        settings["voice_id"] = stored_settings.get("voice_id", "")
        settings["auto_read"] = stored_settings.get("voice_auto_read", "0")
        for setting_name, stored_name, minimum, maximum in (
            ("rate", "voice_rate", -1.0, 1.0),
            ("pitch", "voice_pitch", -1.0, 1.0),
            ("volume", "voice_volume", 0.0, 1.0),
        ):
            try:
                value = float(stored_settings.get(stored_name, settings[setting_name]))
            except ValueError:
                value = float(DEFAULT_VOICE_SETTINGS[setting_name])
            settings[setting_name] = str(min(maximum, max(minimum, value)))
        return settings

    def save_voice_settings(
        self,
        language: str,
        voice_id: str,
        rate: float,
        pitch: float,
        volume: float,
        auto_read: bool = False,
    ):
        if not language.strip():
            raise ValueError("O idioma da voz não pode ficar vazio.")
        if not -1 <= rate <= 1:
            raise ValueError("A velocidade da voz deve estar entre -1 e 1.")
        if not -1 <= pitch <= 1:
            raise ValueError("O tom da voz deve estar entre -1 e 1.")
        if not 0 <= volume <= 1:
            raise ValueError("O volume da voz deve estar entre 0 e 1.")
        values = {
            "voice_language": language,
            "voice_id": voice_id,
            "voice_rate": str(rate),
            "voice_pitch": str(pitch),
            "voice_volume": str(volume),
            "voice_auto_read": "1" if auto_read else "0",
        }
        self.connection.executemany(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            values.items(),
        )
        self.connection.commit()

    def list_persona_templates(self) -> list[dict]:
        rows = self.connection.execute(
            "SELECT id, name, settings FROM persona_templates ORDER BY name COLLATE NOCASE, id"
        )
        return [
            {"id": row["id"], "name": row["name"], "settings": json.loads(row["settings"])}
            for row in rows
        ]

    def save_persona_template(
        self, name: str, settings: dict, template_id: int | None = None,
    ) -> int:
        encoded = json.dumps(settings, ensure_ascii=False)
        with self.connection:
            if template_id is None:
                cursor = self.connection.execute(
                    "INSERT INTO persona_templates (name, settings) VALUES (?, ?)",
                    (name, encoded),
                )
                return int(cursor.lastrowid)
            self.connection.execute(
                "UPDATE persona_templates SET name = ?, settings = ? WHERE id = ?",
                (name, encoded, template_id),
            )
        return template_id

    def delete_persona_template(self, template_id: int):
        with self.connection:
            self.connection.execute(
                "DELETE FROM persona_templates WHERE id = ?", (template_id,),
            )

    def create_chat(
        self,
        title: str,
        model: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        icon_path: str = "",
        fast_mode: bool = False,
        block_repetitive_thinking: bool = True,
        is_favorite: bool = False,
        voice_language: str = "",
        voice_id: str = "",
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO chats (
                title, model, system_prompt, temperature, icon_path, fast_mode,
                block_repetitive_thinking, is_favorite, voice_language, voice_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                model,
                system_prompt,
                temperature,
                icon_path,
                fast_mode,
                block_repetitive_thinking,
                is_favorite,
                voice_language,
                voice_id,
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def branch_chat(self, chat_id: int, through_message_id: int, title: str, *, edited_question=None) -> int | None:
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO chats (
                    title, model, system_prompt, temperature, icon_path, fast_mode,
                    block_repetitive_thinking, voice_language, voice_id
                )
                SELECT ?, model, system_prompt, temperature, icon_path, fast_mode,
                       block_repetitive_thinking, voice_language, voice_id
                FROM chats WHERE id = ? AND EXISTS (
                    SELECT 1 FROM messages WHERE chat_id = chats.id AND id = ?
                        AND role = ? AND interrupted = 0 AND (role = 'user' OR trim(content) <> '')
                        AND id > COALESCE((SELECT MAX(id) FROM messages AS boundary
                            WHERE boundary.chat_id = chats.id AND boundary.context_reset = 1), 0)
                )
                """,
                (title, chat_id, through_message_id, "assistant" if edited_question is None else "user"),
            )
            if cursor.rowcount != 1:
                return None
            branch_id = int(cursor.lastrowid)
            self.connection.execute(
                """
                INSERT INTO messages (
                    chat_id, role, content, image_paths, thinking, interrupted, created_at, context_reset
                )
                SELECT ?, role, CASE WHEN id = ? AND ? IS NOT NULL THEN ? ELSE content END,
                       image_paths, thinking, interrupted, created_at, context_reset
                FROM messages WHERE chat_id = ? AND id <= ? ORDER BY id
                """,
                (branch_id, through_message_id, edited_question, edited_question, chat_id, through_message_id),
            )
            self.connection.execute(
                "INSERT INTO chat_personas SELECT ?, persona_id FROM chat_personas WHERE chat_id = ?",
                (branch_id, chat_id),
            )
        return branch_id

    def list_chats(self, *, hidden: bool | None = None) -> list[sqlite3.Row]:
        return list(self.connection.execute(
            """
            SELECT * FROM chats WHERE ? IS NULL OR is_hidden = ?
            ORDER BY is_favorite DESC, updated_at DESC, id DESC
            """,
            (hidden, hidden),
        ))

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
        block_repetitive_thinking: bool = True,
        is_favorite: bool = False,
        voice_language: str = "",
        voice_id: str = "",
    ):
        self.connection.execute(
            """
            UPDATE chats
            SET title = ?, model = ?, system_prompt = ?, temperature = ?, icon_path = ?,
                fast_mode = ?,
                block_repetitive_thinking = ?,
                is_favorite = ?,
                voice_language = ?,
                voice_id = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                title,
                model,
                system_prompt,
                temperature,
                icon_path,
                fast_mode,
                block_repetitive_thinking,
                is_favorite,
                voice_language,
                voice_id,
                chat_id,
            ),
        )
        self.connection.commit()

    def delete_chat(self, chat_id: int):
        self.connection.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        self.connection.commit()

    def set_chat_fast_mode(self, chat_id: int, enabled: bool):
        with self.connection:
            self.connection.execute(
                "UPDATE chats SET fast_mode = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (enabled, chat_id),
            )

    def set_block_repetitive_thinking(self, chat_id: int, enabled: bool):
        self.connection.execute(
            """
            UPDATE chats
            SET block_repetitive_thinking = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (enabled, chat_id),
        )
        self.connection.commit()

    def set_chat_favorite(self, chat_id: int, enabled: bool):
        self.connection.execute(
            """
            UPDATE chats
            SET is_favorite = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (enabled, chat_id),
        )
        self.connection.commit()

    def set_chat_voice(self, chat_id: int, language: str, voice_id: str):
        self.connection.execute(
            """
            UPDATE chats
            SET voice_language = ?, voice_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (language, voice_id, chat_id),
        )
        self.connection.commit()

    def set_chat_hidden(self, chat_id: int, hidden: bool):
        with self.connection:
            self.connection.execute(
                "UPDATE chats SET is_hidden = ? WHERE id = ?", (hidden, chat_id),
            )

    def add_message(
        self,
        chat_id: int,
        role: str,
        content: str,
        image_paths: list[str] | None = None,
        thinking: str = "",
        interrupted: bool = False,
        *, expected_revision: int | None = None,
    ) -> int | None:
        cursor = self.connection.execute(
            """
            INSERT INTO messages (
                chat_id, role, content, image_paths, thinking, interrupted
            )
            SELECT ?, ?, ?, ?, ?, ?
            WHERE ? IS NULL OR EXISTS (SELECT 1 FROM chats WHERE id = ? AND history_revision = ?)
            """,
            (
                chat_id,
                role,
                content,
                json.dumps(image_paths or []),
                thinking,
                interrupted,
                expected_revision, chat_id, expected_revision,
            ),
        )
        if cursor.rowcount:
            self.connection.execute("UPDATE chats SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (chat_id,))
        self.connection.commit()
        return int(cursor.lastrowid) if cursor.rowcount else None

    def reset_chat_context(self, chat_id: int, *, clear_memory=False) -> bool:
        with self.connection:
            updated = self.connection.execute("""
                UPDATE chats SET history_revision = history_revision + 1, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (chat_id,))
            if not updated.rowcount:
                return False
            last = self.connection.execute(
                "SELECT context_reset FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT 1", (chat_id,),
            ).fetchone()
            if not last or not last[0]:
                self.connection.execute(
                    "INSERT INTO messages(chat_id, role, content, context_reset) VALUES (?, 'system', '', 1)",
                    (chat_id,),
                )
            if clear_memory:
                self.connection.execute("""
                    DELETE FROM persona_memory WHERE persona_id = (
                        SELECT persona_id FROM chat_personas WHERE chat_id = ?
                    )
                """, (chat_id,))
        return True

    def delete_messages(self, chat_id: int, message_id: int, scope: str):
        clauses = {"only": " AND id = ?", "later": " AND id >= ? AND context_reset = 0", "all": ""}
        where = "chat_id = ?" + clauses[scope]
        parameters = (chat_id,) if scope == "all" else (chat_id, message_id)
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            target = self.connection.execute(
                "SELECT 1 FROM messages WHERE chat_id = ? AND id = ? AND role IN ('user', 'assistant')",
                (chat_id, message_id),
            ).fetchone()
            if target is None:
                return None
            attachments = self.connection.execute(
                f"SELECT image_paths FROM messages WHERE {where} AND image_paths != '[]'", parameters,
            ).fetchall()
            self.connection.execute(f"DELETE FROM messages WHERE {where}", parameters)
            self.connection.execute("""
                UPDATE chats SET history_revision = history_revision + 1, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (chat_id,))
        return [row[0] for row in attachments]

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

    def update_message(
        self,
        message_id: int,
        content: str,
        thinking: str,
        interrupted: bool,
        *, expected_revision: int | None = None,
    ) -> bool:
        cursor = self.connection.execute(
            """
            UPDATE messages
            SET content = ?, thinking = ?, interrupted = ?
            WHERE id = ? AND (? IS NULL OR EXISTS (
                SELECT 1 FROM chats WHERE chats.id = messages.chat_id AND history_revision = ?
            ))
            """,
            (content, thinking, interrupted, message_id, expected_revision, expected_revision),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def import_chats(
        self, chats: list[dict], *, templates: list[dict] | None = None,
        preferences: dict | None = None,
    ) -> int:
        with self.connection:
            for chat in chats:
                cursor = self.connection.execute(
                    """
                    INSERT INTO chats (
                        title, model, system_prompt, temperature, icon_path,
                        fast_mode, block_repetitive_thinking, is_favorite, is_hidden,
                        voice_language, voice_id, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chat["title"],
                        chat["model"],
                        chat["system_prompt"],
                        chat["temperature"],
                        chat["icon_path"],
                        chat["fast_mode"],
                        chat["block_repetitive_thinking"],
                        chat["is_favorite"],
                        chat.get("is_hidden", 0),
                        chat["voice_language"],
                        chat["voice_id"],
                        chat["created_at"],
                        chat["updated_at"],
                    ),
                )
                chat_id = int(cursor.lastrowid)
                self.connection.executemany(
                    """
                    INSERT INTO messages (
                        chat_id, role, content, image_paths, thinking,
                        interrupted, created_at, pinned, pin_note, context_reset
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            chat_id,
                            message["role"],
                            message["content"],
                            json.dumps(message["image_paths"]),
                            message["thinking"],
                            message["interrupted"],
                            message["created_at"],
                            message.get("pinned", 0),
                            message.get("pin_note", ""),
                            message.get("context_reset", 0),
                        )
                        for message in chat["messages"]
                    ],
                )
            if templates:
                self.connection.executemany(
                    "INSERT INTO persona_templates (name, settings) VALUES (?, ?)",
                    [(entry["name"], json.dumps(entry["settings"], ensure_ascii=False)) for entry in templates],
                )
            if preferences is not None:
                settings = dict(preferences["appearance"])
                settings.update(
                    {
                        (key if key == "voice_id" else f"voice_{key}"): value
                        for key, value in preferences["voice"].items()
                    }
                )
                settings["simple_mode"] = "1" if preferences["simple_mode"] else "0"
                if "adaptive" in preferences:
                    settings["openpersona_adaptive"] = json.dumps(preferences["adaptive"])
                self.connection.executemany(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    settings.items(),
                )
        return len(chats)

    def get_draft(self, chat_id: int) -> str:
        row = self.connection.execute(
            "SELECT body FROM chat_drafts WHERE chat_id = ?", (chat_id,),
        ).fetchone()
        return row["body"] if row else ""

    def save_draft(self, chat_id: int, body: str):
        with self.connection:
            if body:
                self.connection.execute(
                    "INSERT INTO chat_drafts(chat_id, body) VALUES (?, ?) "
                    "ON CONFLICT(chat_id) DO UPDATE SET body = excluded.body",
                    (chat_id, body),
                )
            else:
                self.connection.execute("DELETE FROM chat_drafts WHERE chat_id = ?", (chat_id,))

    def review_cards(self) -> list[dict]:
        return [dict(row) for row in self.connection.execute(
            "SELECT question, answer FROM study_review ORDER BY rowid"
        )]

    def save_review_card(self, question: str, answer: str):
        with self.connection:
            self.connection.execute(
                "INSERT OR IGNORE INTO study_review(question, answer) VALUES (?, ?)", (question, answer),
            )

    def finish_review_card(self, question: str, answer: str):
        with self.connection:
            self.connection.execute(
                "DELETE FROM study_review WHERE question = ? AND answer = ?", (question, answer),
            )

    def set_pin_note(self, chat_id: int, message_id: int, note: str):
        with self.connection:
            self.connection.execute(
                "UPDATE messages SET pin_note = ? WHERE chat_id = ? AND id = ? AND pinned = 1",
                (note, chat_id, message_id),
            )

    def research_pins(self):
        return self.connection.execute("""
            SELECT messages.id, messages.chat_id, chats.title, messages.content, messages.pin_note
            FROM messages JOIN chats ON chats.id = messages.chat_id
            WHERE messages.pinned = 1 AND chats.is_hidden = 0 ORDER BY messages.id DESC
        """).fetchall()

    def record_performance(self, model, first_text, tokens_per_second, vram_peak):
        with self.connection:
            self.connection.execute("""
                INSERT INTO generation_history(model, first_text, tokens_per_second, vram_peak)
                VALUES (?, ?, ?, ?)
            """, (model, first_text, tokens_per_second, vram_peak))

    def performance_models(self):
        return [row[0] for row in self.connection.execute(
            "SELECT DISTINCT model FROM generation_history ORDER BY model COLLATE NOCASE",
        )]

    def performance_history(self, model=None):
        return self.connection.execute("""
            SELECT model, first_text, tokens_per_second, vram_peak,
                   datetime(measured_at, 'localtime') AS measured_at
            FROM generation_history WHERE ? IS NULL OR model = ? ORDER BY id DESC LIMIT 300
        """, (model, model)).fetchall()

    def set_pinned(self, chat_id: int, message_id: int, pinned: bool):
        with self.connection:
            self.connection.execute(
                "UPDATE messages SET pinned = ? WHERE chat_id = ? AND id = ? "
                "AND role = 'assistant' AND interrupted = 0 AND trim(content) != ''",
                (pinned, chat_id, message_id),
            )

    def list_messages(self, chat_id: int) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT * FROM messages WHERE chat_id = ? ORDER BY id",
                (chat_id,),
            )
        )

    def context_cutoff(self, chat_id: int) -> int:
        return self.connection.execute(
            "SELECT COALESCE(MAX(id), 0) FROM messages WHERE chat_id = ? AND context_reset = 1", (chat_id,),
        ).fetchone()[0]

    def list_context_messages(self, chat_id: int) -> list[sqlite3.Row]:
        return self.connection.execute("""
            SELECT * FROM messages WHERE chat_id = ? AND id > (
                SELECT COALESCE(MAX(id), 0) FROM messages WHERE chat_id = ? AND context_reset = 1
            ) ORDER BY id
        """, (chat_id, chat_id)).fetchall()
