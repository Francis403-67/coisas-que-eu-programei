"""Serialize Mobile operations with the desktop's database and generation worker."""

from collections import deque
from concurrent.futures import Future, TimeoutError
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3
from threading import BoundedSemaphore, Thread
from uuid import uuid4

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QImageReader

from chat_local.attachments import IMAGE_SUFFIXES, remove_unreferenced_images
from chat_local.chess_game import ChessMatch
from chat_local.i18n import tr
from chat_local.mascot import official_persona
from chat_local.mobile.server import MobileServer, Reply


@dataclass(frozen=True)
class Job:
    owner: str
    chat: int
    regenerate: int | None = None


class Rejected(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status


def integer(value, default=0):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,16}", value):
        value = int(value)
    return value if type(value) is int and 0 < value <= 2**53 - 1 else default


def field(data, key, maximum, default=""):
    value = data.get(key, default)
    if not isinstance(value, str) or len(value) > maximum or "\0" in value:
        raise Rejected("invalid")
    return value.strip()


def check_uploads(files, *, avatar=False):
    images, text = [], []
    for name, payload in files:
        display_name = name.replace("\\", "/").split("/")[-1][:100]
        suffix = Path(display_name).suffix.lower()
        if suffix in (".txt", ".md", ".markdown") and not avatar:
            if len(payload) > 65536 or b"\0" in payload:
                raise Rejected("format")
            try:
                text.append((display_name, payload.decode("utf-8-sig")))
            except UnicodeError as exc:
                raise Rejected("format") from exc
            continue
        if suffix not in IMAGE_SUFFIXES:
            raise Rejected("format")
        storage = QBuffer()
        storage.setData(QByteArray(payload))
        storage.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(storage)
        reader.setDecideFormatFromContent(True)
        size = reader.size()
        fmt = bytes(reader.format())
        canonical = {b"png": ".png", b"jpeg": ".jpg", b"webp": ".webp"}.get(fmt)
        if (canonical != (".jpg" if suffix == ".jpeg" else suffix) or not size.isValid()
                or size.width() * size.height() > 8_000_000 or reader.read().isNull()):
            raise Rejected("format")
        images.append((canonical, payload))
    return images, text


class MobileController(QObject):
    incoming = Signal(object)
    chess_finished = Signal(str, object, str)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.db = window.database
        self.server = None
        self.configuration = None
        self.queue = deque()
        self.current = None
        self.outcomes = {}
        self.dedup = {}
        self.chess = {}
        self.game_busy = False
        self.game_pending = deque()
        self.last_db = 0
        self.last_job = None
        self.last_models = ()
        self.approvals = set()
        self.pairing_code = ""
        self.calls = BoundedSemaphore(12)
        self.incoming.connect(self.handle)
        self.chess_finished.connect(self.finish_chess)
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.pump)

    def start(self, address, port, **options):
        if self.server:
            return
        self.server = MobileServer(address, port, self.dispatch, **options)
        self.configuration = address, port, options
        self.last_db = self.db.connection.total_changes
        self.last_models = tuple(self.window.installed_models)
        self.server.start()
        self.timer.start()

    def stop(self):
        server, self.server = self.server, None
        self.timer.stop()
        self.queue.clear()
        self.chess.clear()
        self.game_pending.clear()
        self.outcomes.clear()
        self.approvals.clear()
        self.pairing_code = ""
        self.dedup.clear()
        if self.current and self.window.remote_generation and self.window.worker:
            self.window.worker.cancel()
        self.current = None
        if server:
            server.router.updates.close()
            server.router.auth.clear()
            # The socket thread is independent of the Qt database dispatcher.
            Thread(target=server.stop, daemon=True).start()

    def notify(self):
        if self.server:
            self.server.router.updates.changed()

    def dispatch(self, owner, action, values, files):
        if not self.calls.acquire(blocking=False):
            return Reply({"error": "rate"}, 429)
        try:
            images, text = check_uploads(files, avatar=action == "persona")
            future = Future()
            self.incoming.emit((owner, action, values, images, text, future))
            try:
                return future.result(timeout=7)
            except TimeoutError:
                future.cancel()
                return Reply({"error": "busy"}, 503)
        except Rejected as exc:
            return Reply({"error": exc.code}, exc.status)
        finally:
            self.calls.release()

    @Slot(object)
    def handle(self, task):
        owner, action, values, images, text, future = task
        if not future.set_running_or_notify_cancel():
            return
        try:
            if not self.server or not any(device.id == owner for device in self.server.router.auth.devices()[1]):
                raise Rejected("auth", 401)
            request_id = field(values, "request", 64)
            if action in {"send", "edit", "create", "persona", "regenerate"} and not re.fullmatch("[a-f0-9]{32}", request_id):
                raise Rejected("invalid")
            use_dedup = action not in ("state", "asset") and bool(request_id)
            key = (owner, action, request_id)
            if use_dedup and key in self.dedup:
                reply = self.dedup[key]
            else:
                reply = self.run(owner, action, values, images, text)
                if use_dedup:
                    self.dedup[key] = reply
                    if len(self.dedup) > 512:
                        del self.dedup[next(iter(self.dedup))]
        except Rejected as exc:
            reply = Reply({"error": exc.code}, exc.status)
        except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error):
            reply = Reply({"error": "failed"}, 500)
        future.set_result(reply)

    def reserved(self, chat):
        return ((self.current is not None and self.current.chat == chat)
                or any(job.chat == chat for job in self.queue))

    def get_chat(self, chat):
        row = self.db.get_chat(chat)
        if not row or row["is_hidden"]:
            raise Rejected("missing", 404)
        return row

    def get_message(self, chat, identity):
        row = self.db.connection.execute(
            "SELECT * FROM messages WHERE chat_id=? AND id=? AND role IN ('assistant','user')", (chat, identity),
        ).fetchone()
        if not row:
            raise Rejected("missing", 404)
        return row

    def refresh_desktop(self, chat=None, *, listing=True):
        if listing:
            if self.window.chat_id and not self.db.get_chat(self.window.chat_id):
                self.window.clear_active_chat()
            self.window.load_chats()
        if chat == self.window.chat_id and chat is not None:
            if self.window.worker_thread is None or self.window.generating_chat_id != chat:
                self.window.render_current_chat(keep_thinking_open=True)
        self.notify()

    def enqueue(self, owner, chat, regenerate=None):
        self.queue.append(Job(owner, chat, regenerate))
        self.outcomes[chat] = "queued"
        if len(self.outcomes) > 128:
            self.outcomes.pop(next(iter(self.outcomes)))
        self.notify()

    def pump(self):
        if not self.server:
            return
        pending, sessions = self.server.router.auth.devices()
        pending_ids = {device.id for device in pending if not device.approved}
        if pending_ids - self.approvals:
            self.window.status_label.setText(tr("Dispositivo aguardando autorização em Ferramentas → OpenPersona Mobile."))
        self.approvals = pending_ids
        owners = {device.id for device in sessions}
        for job in tuple(self.queue):
            if job.owner not in owners:
                self.queue.remove(job)
                self.outcomes[job.chat] = "cancelled"
                self.notify()
        if self.current and self.current.owner not in owners and self.window.worker:
            self.window.worker.cancel()
        for owner in tuple(self.chess):
            if owner not in owners:
                del self.chess[owner]
        changes = self.db.connection.total_changes
        job = self.window.generating_chat_id
        models = tuple(self.window.installed_models)
        if (changes, job, models) != (self.last_db, self.last_job, self.last_models):
            self.last_db, self.last_job, self.last_models = changes, job, models
            self.notify()
        if self.window.worker_thread is not None or self.game_busy:
            return
        if self.queue:
            self.current = job = self.queue.popleft()
            chat = self.db.get_chat(job.chat)
            candidate = not job.regenerate or self.db.connection.execute(
                "SELECT max(id) FROM messages WHERE chat_id=?", (job.chat,),
            ).fetchone()[0] == job.regenerate
            if (chat and candidate and not chat["is_hidden"] and chat["model"] in models
                    and self.window.request_response(regenerating_message_id=job.regenerate, remote_chat_id=job.chat)):
                self.outcomes[job.chat] = "running"
                self.notify()
            else:
                self.outcome("failed")
        elif self.game_pending:
            self.start_chess_move(self.game_pending.popleft())

    def outcome(self, result):
        if self.current:
            self.outcomes[self.current.chat] = result
            self.current = None
            self.notify()

    def state(self, owner, values):
        db = self.db.connection
        query = field(values, "q", 120)
        chat = integer(values.get("chat"))
        offset = min(integer(values.get("offset")), 50_000)
        chats = db.execute("""
            SELECT id, title, model FROM chats
            WHERE is_hidden=0 AND (?='' OR instr(lower(title), lower(?)) OR EXISTS (
                SELECT 1 FROM messages WHERE chat_id=chats.id AND instr(lower(content), lower(?))
            ))
            ORDER BY updated_at DESC, id DESC LIMIT 101 OFFSET ?
        """, (query, query, query, offset)).fetchall()
        personas = []
        for entry in self.db.list_persona_templates():
            config = entry["settings"]
            layers = config.get("mobile_profile", {})
            if not isinstance(layers, dict):
                layers = {}
            personas.append({"id": entry["id"], "name": entry["name"], "model": config.get("model"),
                             "avatar": bool(config.get("icon_path")), "personality": layers.get("personality", config.get("system_prompt")),
                             "behavior": layers.get("behavior", ""), "style": layers.get("style", "")})
        mascot = self.db.get_mascot_settings()
        data = {"chats": [dict(row) for row in chats[:100]], "chat_more": len(chats) > 100,
                "personas": personas, "models": list(self.window.installed_models),
                "mascot": mascot.visible, "animated": mascot.animated,
                "active": self.window.generating_chat_id, "queue": len(self.queue),
                "revision": self.server.router.updates.revision, "game": self.chess_state(owner)}
        if not chat:
            return data
        row = self.db.get_chat(chat)
        if not row or row["is_hidden"]:
            return data
        before = integer(values.get("before"), 2**53 - 1)
        rows = db.execute("""
            SELECT id, role, content, image_paths, pinned, interrupted, context_reset
            FROM messages WHERE chat_id=? AND id<? ORDER BY id DESC LIMIT 41
        """, (chat, before)).fetchall()
        data["chat"] = {"id": chat, "title": row["title"], "model": row["model"],
                        "history_revision": row["history_revision"],
                        "status": self.outcomes.get(chat),
                        "can_stop": bool((self.current and self.current.owner == owner and self.current.chat == chat)
                                         or any(j.owner == owner and j.chat == chat for j in self.queue))}
        metric = self.window.pending_generation_metrics
        if metric and self.window.generating_chat_id == chat and metric[2] >= 0:
            data["chat"]["rate"] = round(metric[2], 1)
        else:
            latest = db.execute(
                "SELECT tokens_per_second FROM generation_history WHERE model=? AND tokens_per_second IS NOT NULL "
                "ORDER BY id DESC LIMIT 1", (row["model"],),
            ).fetchone()
            if latest:
                data["chat"]["rate"] = round(latest[0], 1)
        data["more"] = len(rows) > 40
        data["messages"] = [dict(row) for row in reversed(rows[:40])]
        for message in data["messages"]:
            message["images"] = min(len(json.loads(message.pop("image_paths"))), 16)
        return data

    def asset(self, values):
        identity, index = integer(values.get("id")), values.get("index")
        if not identity or type(index) is not int or not 0 <= index < 16:
            raise Rejected("missing", 404)
        if values.get("kind") == "message":
            row = self.db.connection.execute("""
                SELECT image_paths FROM messages JOIN chats ON chats.id=messages.chat_id
                WHERE messages.id=? AND is_hidden=0
            """, (identity,)).fetchone()
            paths = json.loads(row[0]) if row else []
            if index >= len(paths):
                raise Rejected("missing", 404)
            path = Path(paths[index])
        elif values.get("kind") == "persona" and index == 0:
            template = next((item for item in self.db.list_persona_templates() if item["id"] == identity), None)
            path = Path(template["settings"].get("icon_path", "")) if template else Path()
        else:
            raise Rejected("missing", 404)
        types = {".png": "image/png", ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".webp": "image/webp"}
        resolved = path.resolve()
        if (path.is_symlink() or not resolved.is_relative_to(self.window.attachments_dir.resolve())
                or path.suffix.lower() not in types or not resolved.is_file() or resolved.stat().st_size > 12*1024**2):
            raise Rejected("missing", 404)
        return Reply(resolved.read_bytes(), mime=types[path.suffix.lower()])

    def store_images(self, images):
        paths = []
        root = self.window.attachments_dir
        root.mkdir(parents=True, exist_ok=True)
        for suffix, payload in images:
            path = root / (uuid4().hex + suffix)
            with path.open("xb") as destination:
                destination.write(payload)
            paths.append(str(path))
        return paths

    def clean(self, groups):
        remove_unreferenced_images(self.db, self.window.attachments_dir, groups, self.window.pending_images)

    def model(self, values, default=""):
        model = field(values, "model", 180, default)
        if model not in self.window.installed_models:
            raise Rejected("model", 409)
        return model

    def run(self, owner, action, values, images, text):
        if action == "state":
            return Reply(self.state(owner, values))
        if action == "asset":
            return self.asset(values)
        if action.startswith("chess_"):
            return Reply(self.chess_action(owner, action, values))
        if action == "persona":
            return Reply(self.save_persona(values, images))
        if action == "create":
            return Reply(self.create_chat(values))
        if action not in {"rename", "model", "delete", "send", "edit", "regenerate", "remove", "pin", "reset", "stop"}:
            raise Rejected("missing", 404)
        chat = integer(values.get("chat"))
        row = self.get_chat(chat)
        message_id = integer(values.get("message"))
        if action == "stop":
            self.stop_job(owner, chat)
            return Reply({"ok": True})
        if action != "rename" and (self.reserved(chat) or self.window.generating_chat_id == chat):
            raise Rejected("busy", 409)
        if action in ("send", "edit", "regenerate"):
            return Reply({"chat": self.continue_chat(owner, action, row, message_id, values, images, text)})
        with self.db.connection as db:
            if action == "rename":
                title = field(values, "title", 100)
                if not title:
                    raise Rejected("invalid")
                db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat))
                if chat == self.window.chat_id:
                    from PySide6.QtCore import QSignalBlocker
                    with QSignalBlocker(self.window.title_edit):
                        self.window.title_edit.setText(title)
            elif action == "model":
                model = self.model(values)
                db.execute("UPDATE chats SET model=? WHERE id=?", (model, chat))
                if chat == self.window.chat_id:
                    from PySide6.QtCore import QSignalBlocker
                    with QSignalBlocker(self.window.model_combo):
                        self.window.model_combo.setCurrentText(model)
            elif action == "delete":
                groups = [message["image_paths"] for message in self.db.list_messages(chat)]
                self.db.delete_chat(chat)
                self.clean(groups)
            elif action == "remove":
                groups = self.db.delete_messages(chat, message_id, "only")
                if groups is None:
                    raise Rejected("missing", 404)
                self.clean(groups)
            elif action == "reset":
                self.db.reset_chat_context(chat, clear_memory=values.get("clear_memory") is True)
            elif action == "pin":
                target = self.get_message(chat, message_id)
                if target["role"] != "assistant" or target["interrupted"] or not target["content"].strip():
                    raise Rejected("invalid")
                self.db.set_pinned(chat, message_id, values.get("pinned") is True)
        self.refresh_desktop(chat)
        return Reply({"ok": True})

    def create_chat(self, values):
        persona = values.get("persona")
        config = {}
        label = "Nova conversa"
        if persona == "official":
            item = official_persona()
            config, label = item["settings"], item["name"]
        elif integer(persona):
            item = next((i for i in self.db.list_persona_templates() if i["id"] == integer(persona)), None)
            if not item:
                raise Rejected("missing", 404)
            config, label = item["settings"], item["name"]
        model = self.model(values, config.get("model") or "")
        title = field(values, "title", 100) or label
        options = {key: value for key, value in config.items() if key not in ("model", "mobile_profile")}
        chat = self.db.create_chat(title, model, **options)
        if integer(persona):
            with self.db.connection as db:
                db.execute("INSERT INTO chat_personas VALUES (?, ?)", (chat, integer(persona)))
        self.refresh_desktop()
        return {"chat": chat}

    def save_persona(self, data, images):
        name = field(data, "name", 80)
        if not name:
            raise Rejected("invalid")
        model = self.model(data)
        layers = {key: field(data, key, 2500) for key in ("personality", "behavior", "style")}
        prompt = "\n\n".join(f"{label}:\n{layers[key]}" for key, label in (
            ("personality", "Personality"), ("behavior", "Behaviour"), ("style", "Response style"),
        ) if layers[key])
        identity = integer(data.get("id"))
        old = next((item["settings"] for item in self.db.list_persona_templates() if item["id"] == identity), None)
        if identity and old is None:
            raise Rejected("missing", 404)
        old = old or {}
        icon = old.get("icon_path", "")
        if images:
            icon = self.store_images(images)[0]
        settings = {**old, "system_prompt": prompt, "model": model, "icon_path": icon,
                    "temperature": old.get("temperature", .7), "mobile_profile": layers,
                    "voice_language": old.get("voice_language", ""), "voice_id": old.get("voice_id", "")}
        try:
            result = self.db.save_persona_template(name, settings, identity or None)
        except sqlite3.Error:
            if images:
                self.clean([json.dumps([icon])])
            raise
        if images and old.get("icon_path"):
            self.clean([json.dumps([old["icon_path"]])])
        self.notify()
        return {"persona": result}

    def continue_chat(self, owner, action, row, message_id, values, images, text):
        if len(self.queue) >= 6:
            raise Rejected("capacity", 429)
        chat = row["id"]
        self.model({}, row["model"])
        body = field(values, "text", 16000)
        if action == "regenerate":
            last = self.db.connection.execute(
                "SELECT id, role, context_reset FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT 1", (chat,),
            ).fetchone()
            if not last or last["context_reset"] or last["role"] != "assistant" or last["id"] != message_id:
                raise Rejected("stale", 409)
            self.enqueue(owner, chat, message_id)
            return chat
        if action == "edit":
            item = self.get_message(chat, message_id)
            if item["role"] != "user" or not body:
                raise Rejected("invalid")
            chat = self.db.branch_chat(chat, item["id"], f'{row["title"][:80]} · Mobile', edited_question=body)
            if not chat:
                raise Rejected("stale", 409)
        else:
            for name, content in text:
                body += f"\n\n[{name}]\n{content}"
            if not body.strip() and not images:
                raise Rejected("invalid")
            paths = self.store_images(images)
            try:
                self.db.add_message(chat, "user", body.strip(), paths)
            except sqlite3.Error:
                self.clean([json.dumps(paths)])
                raise
        self.enqueue(owner, chat)
        self.refresh_desktop(chat)
        return chat

    def stop_job(self, owner, chat):
        if self.current and self.current.owner == owner and self.current.chat == chat and self.window.worker:
            self.window.worker.cancel()
        else:
            slot = next((item for item in self.queue if item.owner == owner and item.chat == chat), None)
            if not slot:
                raise Rejected("missing", 404)
            self.queue.remove(slot)
            self.outcomes[chat] = "cancelled"
        self.notify()

    def chess_state(self, owner):
        entry = self.chess.get(owner)
        if not entry:
            return None
        match = entry["match"]
        white = match.game.state.player == "w"
        return {"fen": match.game.get_fen(), "legal": match.legal_moves if white and not match.result() else [],
                "result": match.result(), "model": entry["model"], "waiting": entry["waiting"],
                "retry": not white and not entry["waiting"] and not match.result()}

    def chess_action(self, owner, action, values):
        if action == "chess_new":
            if self.chess.get(owner, {}).get("waiting"):
                raise Rejected("busy", 409)
            self.chess[owner] = {"match": ChessMatch(), "model": self.model(values), "waiting": False}
        elif action in ("chess_move", "chess_retry"):
            entry = self.chess.get(owner)
            if not entry or entry["waiting"]:
                raise Rejected("busy", 409)
            match = entry["match"]
            if action == "chess_move":
                move = field(values, "move", 5)
                if match.game.state.player != "w" or not match.play(move):
                    raise Rejected("invalid")
            elif match.game.state.player != "b":
                raise Rejected("invalid")
            if not match.result():
                entry["waiting"] = True
                self.game_pending.append(owner)
        else:
            raise Rejected("missing", 404)
        self.notify()
        return self.chess_state(owner)

    def start_chess_move(self, owner):
        entry = self.chess.get(owner)
        if not entry or not entry["waiting"]:
            return
        self.game_busy = True
        match = entry["match"]
        model, fen, moves = entry["model"], match.game.get_fen(), match.legal_moves

        def think():
            try:
                move = self.window.ollama.choose_chess_move(model, fen, moves)
            except Exception:
                move = ""
            try:
                self.chess_finished.emit(owner, entry, move)
            except RuntimeError:
                pass

        Thread(target=think, daemon=True, name="Mobile chess").start()

    def finish_chess(self, owner, entry, move):
        self.game_busy = False
        if self.chess.get(owner) is entry:
            entry["waiting"] = False
            if move:
                entry["match"].play(move)
        self.notify()
