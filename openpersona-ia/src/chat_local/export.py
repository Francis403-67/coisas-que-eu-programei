import json
from pathlib import Path
from typing import Any

from chat_local.i18n import tr


def attachment_display_name(path: str) -> str:
    name = Path(path).name
    prefix = name[:32]
    if len(name) > 33 and name[32] == "_" and all(
        character in "0123456789abcdef" for character in prefix
    ):
        return name[33:]
    return name


def format_chat_export(
    title: str,
    messages: list[dict[str, Any]],
    markdown: bool = True,
) -> str:
    lines = [f"# {title}", ""] if markdown else [title, "=" * len(title), ""]
    for message in messages:
        if message.get("context_reset"):
            lines.extend((tr("Contexto da persona reiniciado."), ""))
            continue
        role = message["role"]
        label = "Você" if role == "user" else "IA"
        if role == "assistant" and message.get("interrupted"):
            label = "IA (geração interrompida)"
        image_paths = json.loads(message.get("image_paths", "[]"))
        if markdown:
            lines.extend((f"## {label}", "", message["content"], ""))
            for image_path in image_paths:
                lines.append(f"Imagem anexada: {attachment_display_name(image_path)}")
            lines.append("")
        else:
            lines.extend((f"{label}:", message["content"]))
            for image_path in image_paths:
                lines.append(
                    f"[Imagem anexada: {attachment_display_name(image_path)}]"
                )
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
