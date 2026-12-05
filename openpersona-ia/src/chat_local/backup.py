import base64
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

from chat_local.database import Database


BACKUP_FORMAT = "openpersona-chat-backup"
BACKUP_VERSION = 1


def _encode_asset(path: str) -> dict[str, str]:
    file_path = Path(path)
    return {
        "name": file_path.name,
        "data": base64.b64encode(file_path.read_bytes()).decode("ascii"),
    }


def create_backup(database: Database) -> dict:
    chats = []
    for row in database.list_chats():
        chat = dict(row)
        icon = _encode_asset(chat["icon_path"]) if chat["icon_path"] else None
        messages = []
        for row_message in database.list_messages(chat["id"]):
            message = dict(row_message)
            image_paths = json.loads(message.pop("image_paths"))
            message.pop("id")
            message.pop("chat_id")
            message["images"] = [_encode_asset(path) for path in image_paths]
            messages.append(message)

        chat.pop("id")
        chat["icon"] = icon
        chat["messages"] = messages
        chats.append(chat)
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "chats": chats,
    }


def import_backup(database: Database, backup: dict, attachments_dir: Path) -> int:
    if not isinstance(backup, dict):
        raise ValueError("O arquivo não contém um backup válido.")
    if backup.get("format") != BACKUP_FORMAT or backup.get("version") != BACKUP_VERSION:
        raise ValueError("O formato ou a versão do backup não é compatível.")
    source_chats = backup.get("chats")
    if not isinstance(source_chats, list):
        raise ValueError("O backup não contém uma lista de conversas.")

    chats_to_import = []
    assets_to_copy = []

    def decode_asset(asset) -> bytes:
        if not isinstance(asset, dict):
            raise ValueError("Um arquivo anexado ao backup está inválido.")
        data = asset.get("data")
        if not isinstance(data, str):
            raise ValueError("Um arquivo anexado ao backup está inválido.")
        try:
            return base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError("Um arquivo anexado ao backup está corrompido.") from exc

    for source_chat in source_chats:
        if not isinstance(source_chat, dict):
            raise ValueError("Uma conversa do backup está inválida.")
        for key in ("title", "model", "system_prompt"):
            if not isinstance(source_chat.get(key), str):
                raise ValueError(f"O campo '{key}' de uma conversa está inválido.")
        temperature = source_chat.get("temperature")
        if (
            isinstance(temperature, bool)
            or not isinstance(temperature, (int, float))
            or not 0 <= temperature <= 2
        ):
            raise ValueError("A temperatura de uma conversa está inválida.")
        source_messages = source_chat.get("messages")
        if not isinstance(source_messages, list):
            raise ValueError("Uma conversa não contém mensagens válidas.")

        icon = source_chat.get("icon")
        icon_path = ""
        if icon is not None:
            icon_bytes = decode_asset(icon)
            icon_name = Path(str(icon.get("name", "icon"))).name
            icon_path = str(attachments_dir / f"{uuid4().hex}_{icon_name}")
            assets_to_copy.append((Path(icon_path), icon_bytes))

        chat = {
            "title": source_chat["title"],
            "model": source_chat["model"],
            "system_prompt": source_chat["system_prompt"],
            "temperature": float(temperature),
            "icon_path": icon_path,
            "fast_mode": int(bool(source_chat.get("fast_mode", False))),
            "block_repetitive_thinking": int(
                bool(source_chat.get("block_repetitive_thinking", True))
            ),
            "is_favorite": int(bool(source_chat.get("is_favorite", False))),
            "voice_language": str(source_chat.get("voice_language", "")),
            "voice_id": str(source_chat.get("voice_id", "")),
            "created_at": str(source_chat.get("created_at", "")),
            "updated_at": str(source_chat.get("updated_at", "")),
            "messages": [],
        }

        for source_message in source_messages:
            if not isinstance(source_message, dict):
                raise ValueError("Uma mensagem do backup está inválida.")
            role = source_message.get("role")
            content = source_message.get("content")
            if role not in {"user", "assistant", "system"} or not isinstance(
                content, str
            ):
                raise ValueError("O conteúdo de uma mensagem do backup está inválido.")
            images = source_message.get("images", [])
            if not isinstance(images, list):
                raise ValueError("A lista de imagens de uma mensagem está inválida.")
            image_paths = []
            for image in images:
                image_bytes = decode_asset(image)
                image_name = Path(str(image.get("name", "image"))).name
                image_path = attachments_dir / f"{uuid4().hex}_{image_name}"
                image_paths.append(str(image_path))
                assets_to_copy.append((image_path, image_bytes))
            chat["messages"].append(
                {
                    "role": role,
                    "content": content,
                    "image_paths": image_paths,
                    "thinking": str(source_message.get("thinking", "")),
                    "interrupted": int(bool(source_message.get("interrupted", False))),
                    "created_at": str(source_message.get("created_at", "")),
                }
            )
        chats_to_import.append(chat)

    copied_paths = []
    try:
        if assets_to_copy:
            attachments_dir.mkdir(parents=True, exist_ok=True)
        for path, content in assets_to_copy:
            path.write_bytes(content)
            copied_paths.append(path)
        return database.import_chats(chats_to_import)
    except (OSError, sqlite3.Error):
        for path in copied_paths:
            path.unlink(missing_ok=True)
        raise
