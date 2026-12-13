import base64
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from uuid import uuid4

from chat_local.adaptive import AdaptivePreferences
from chat_local.database import APPEARANCE_OPTIONS, DEFAULT_APPEARANCE_SETTINGS, DEFAULT_VOICE_SETTINGS, Database
from chat_local.export import attachment_display_name
from chat_local.platform_support import is_windows, portable_filename


BACKUP_FORMAT = "openpersona-chat-backup"
BACKUP_VERSION = 2


def _encode_asset(path: str) -> dict[str, str]:
    file_path = Path(path)
    return {
        "name": attachment_display_name(path),
        "data": base64.b64encode(file_path.read_bytes()).decode("ascii"),
    }


def _optional_asset(path: str) -> dict[str, str] | None:
    return _encode_asset(path) if path else None


def create_backup(database: Database) -> dict:
    chats = []
    for row in database.list_chats():
        chat = dict(row)
        icon = _optional_asset(chat.pop("icon_path"))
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
    templates = []
    for entry in database.list_persona_templates():
        settings = entry["settings"].copy()
        templates.append({
            "name": entry["name"],
            "settings": settings,
            "icon": _optional_asset(settings.pop("icon_path", "")),
        })
    appearance = database.get_appearance_settings()
    background = _optional_asset(appearance.pop("background_image"))
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "chats": chats,
        "persona_templates": templates,
        "preferences": {
            "appearance": appearance,
            "background": background,
            "voice": database.get_voice_settings(),
            "simple_mode": database.get_simple_mode(),
            "adaptive": asdict(database.get_adaptive_preferences()),
        },
    }


def _validated_preferences(source: dict) -> dict:
    if not isinstance(source, dict) or not isinstance(source.get("simple_mode"), bool):
        raise ValueError("As preferências do backup estão inválidas.")
    appearance = source.get("appearance")
    voice = source.get("voice")
    appearance_keys = DEFAULT_APPEARANCE_SETTINGS.keys() - {"background_image"}
    if (
        not isinstance(appearance, dict)
        or not isinstance(voice, dict)
        or not all(isinstance(appearance.get(key), str) for key in appearance_keys)
        or not all(isinstance(voice.get(key), str) for key in DEFAULT_VOICE_SETTINGS)
    ):
        raise ValueError("As preferências de aparência ou voz estão inválidas.")
    for key, options in APPEARANCE_OPTIONS.items():
        if appearance[key] not in options:
            raise ValueError("O backup contém uma opção de aparência desconhecida.")
    if (
        not 10 <= int(appearance["font_size"]) <= 24
        or not 0 <= int(appearance["background_opacity"]) <= 100
        or not voice["language"].strip()
        or voice["auto_read"] not in {"0", "1"}
        or not -1 <= float(voice["rate"]) <= 1
        or not -1 <= float(voice["pitch"]) <= 1
        or not 0 <= float(voice["volume"]) <= 1
    ):
        raise ValueError("As preferências do backup estão fora dos limites aceitos.")
    preferences = {
        "appearance": {key: appearance[key] for key in appearance_keys},
        "voice": {key: voice[key] for key in DEFAULT_VOICE_SETTINGS},
        "simple_mode": source["simple_mode"],
    }
    if "adaptive" in source:
        preferences["adaptive"] = asdict(AdaptivePreferences.from_dict(source["adaptive"]))
    return preferences


def _validated_persona(entry: dict) -> dict:
    if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"].strip():
        raise ValueError("Uma persona da biblioteca está inválida.")
    settings = entry.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("As configurações de uma persona estão inválidas.")
    text_keys = ("model", "system_prompt", "voice_language", "voice_id")
    if not all(isinstance(settings.get(key), str) for key in text_keys):
        raise ValueError("As configurações de uma persona estão inválidas.")
    temperature = settings.get("temperature")
    if type(temperature) not in (float, int) or not 0 <= temperature <= 2:
        raise ValueError("A temperatura de uma persona está inválida.")
    result = {key: settings[key] for key in text_keys}
    result.update(
        temperature=temperature,
        fast_mode=bool(settings.get("fast_mode", False)),
        block_repetitive_thinking=bool(settings.get("block_repetitive_thinking", True)),
    )
    profile = settings.get("mobile_profile")
    if isinstance(profile, dict) and all(
        isinstance(profile.get(key), str) and len(profile[key]) <= 2500 for key in ("personality", "behavior", "style")
    ):
        result["mobile_profile"] = {key: profile[key] for key in ("personality", "behavior", "style")}
    return {"name": entry["name"], "settings": result}


def import_backup(database: Database, backup: dict, attachments_dir: Path) -> int:
    if not isinstance(backup, dict):
        raise ValueError("O arquivo não contém um backup válido.")
    version = backup.get("version")
    if backup.get("format") != BACKUP_FORMAT or type(version) is not int or version not in (1, BACKUP_VERSION):
        raise ValueError("O formato ou a versão do backup não é compatível.")
    source_chats = backup.get("chats")
    if not isinstance(source_chats, list):
        raise ValueError("O backup não contém uma lista de conversas.")

    chats_to_import = []
    assets_to_copy = []

    def restore_asset(asset, default_name: str) -> str:
        if asset is None:
            return ""
        if not isinstance(asset, dict):
            raise ValueError("Um arquivo anexado ao backup está inválido.")
        data = asset.get("data")
        if not isinstance(data, str):
            raise ValueError("Um arquivo anexado ao backup está inválido.")
        try:
            content = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError("Um arquivo anexado ao backup está corrompido.") from exc
        name = PurePosixPath(str(asset.get("name", default_name)).replace("\\", "/")).name
        if not name or "\0" in name:
            raise ValueError("O nome de um arquivo anexado está inválido.")
        if is_windows():
            name = portable_filename(name) or default_name
        path = attachments_dir / f"{uuid4().hex}_{name}"
        assets_to_copy.append((path, content))
        return str(path)

    templates = []
    preferences = None
    if version == BACKUP_VERSION:
        source_templates = backup.get("persona_templates")
        if not isinstance(source_templates, list):
            raise ValueError("A biblioteca de personas do backup está inválida.")
        for source_template in source_templates:
            template = _validated_persona(source_template)
            template["settings"]["icon_path"] = restore_asset(source_template.get("icon"), "persona.png")
            templates.append(template)
        source_preferences = backup.get("preferences")
        preferences = _validated_preferences(source_preferences)
        preferences["appearance"]["background_image"] = restore_asset(
            source_preferences.get("background"), "fundo.png"
        )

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

        chat = {
            "title": source_chat["title"],
            "model": source_chat["model"],
            "system_prompt": source_chat["system_prompt"],
            "temperature": float(temperature),
            "icon_path": restore_asset(source_chat.get("icon"), "icone.png"),
            "fast_mode": int(bool(source_chat.get("fast_mode", False))),
            "block_repetitive_thinking": int(
                bool(source_chat.get("block_repetitive_thinking", True))
            ),
            "is_favorite": int(bool(source_chat.get("is_favorite", False))),
            "is_hidden": int(source_chat.get("is_hidden") in (True, 1)),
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
            if role not in ("user", "assistant", "system") or not isinstance(
                content, str
            ):
                raise ValueError("O conteúdo de uma mensagem do backup está inválido.")
            images = source_message.get("images", [])
            if not isinstance(images, list) or any(image is None for image in images):
                raise ValueError("A lista de imagens de uma mensagem está inválida.")
            image_paths = [restore_asset(image, "imagem.png") for image in images]
            context_reset = int(role == "system" and not content and not images
                                and source_message.get("context_reset") in (True, 1))
            interrupted = int(bool(source_message.get("interrupted", False)))
            pinned = int(role == "assistant" and not interrupted and bool(content.strip())
                         and source_message.get("pinned") in (True, 1))
            chat["messages"].append(
                {
                    "role": role,
                    "content": content,
                    "image_paths": image_paths,
                    "thinking": str(source_message.get("thinking", "")),
                    "interrupted": interrupted,
                    "context_reset": context_reset,
                    "pinned": pinned,
                    "pin_note": str(source_message.get("pin_note", "")) if pinned else "",
                    "created_at": str(source_message.get("created_at", "")),
                }
            )
        chats_to_import.append(chat)

    copied_paths = []
    try:
        if assets_to_copy:
            attachments_dir.mkdir(parents=True, exist_ok=True)
        for path, content in assets_to_copy:
            with path.open("xb") as file:
                copied_paths.append(path)
                file.write(content)
        return database.import_chats(chats_to_import, templates=templates, preferences=preferences)
    except (OSError, sqlite3.Error):
        for path in copied_paths:
            path.unlink(missing_ok=True)
        raise
