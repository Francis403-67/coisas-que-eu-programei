import json
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout, QLineEdit,
    QListWidget, QListWidgetItem, QTextEdit, QVBoxLayout,
)

from chat_local.i18n import tr


def edit_persona(parent, current):
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Editor avançado de persona"))
    layout = QFormLayout(dialog)
    labels = ("Personalidade", "Comportamento", "Estilo de resposta")
    # Store the structured fields in the existing system prompt.
    parts = current.rsplit("\n\n", 1)
    lines = parts[-1].splitlines()
    prefixes = ("Personalidade: ", "Comportamento: ", "Estilo de resposta: ")
    structured = len(lines) == 3 and all(line.startswith(key) for line, key in zip(lines, prefixes))
    notes = QTextEdit()
    notes.setPlainText(parts[0] if structured and len(parts) == 2 else "" if structured else current)
    layout.addRow(tr("Instrucoes"), notes)
    fields = []
    for index, label in enumerate(labels):
        field = QLineEdit(lines[index][len(prefixes[index]):] if structured else "")
        layout.addRow(tr(label), field)
        fields.append(field)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    dialog.resize(500, 320)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    values = [field.text().strip() for field in fields]
    base = notes.toPlainText().strip()
    if any(values):
        block = "\n".join(prefix + value for prefix, value in zip(prefixes, values))
        return "\n\n".join(filter(None, (base, block)))
    return base


def local_extensions(directory: Path):
    for path in sorted(directory.glob("*.json")):
        try:
            if path.stat().st_size > 65536:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                continue
            title, prompt = data.get("name"), data.get("prompt")
            if isinstance(title, str) and isinstance(prompt, str) and title.strip() and prompt.strip():
                yield f"extension:{path.stem}", title.strip()[:80], prompt.strip()
        except (OSError, ValueError):
            continue


def dashboard_preferences():
    raw = QSettings("OPENpersona", "OPENpersona.ia").value("dashboard", "{}", str)
    try:
        preferences = json.loads(raw)
    except ValueError:
        return {}
    return preferences if isinstance(preferences, dict) else {}


def edit_dashboard(parent, entries):
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Organizar atalhos"))
    layout = QVBoxLayout(dialog)
    items = QListWidget()
    items.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    for key, label, enabled in entries:
        item = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, key)
        item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        items.addItem(item)
    layout.addWidget(items)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        order = {}
        for index in range(items.count()):
            item = items.item(index)
            order[item.data(Qt.ItemDataRole.UserRole)] = item.checkState() == Qt.CheckState.Checked
        QSettings("OPENpersona", "OPENpersona.ia").setValue("dashboard", json.dumps(order))
        return True
    return False


def show_clue_notebook(parent, entries):
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Caderno de pistas"))
    dialog.resize(420, 250)
    layout = QVBoxLayout(dialog)
    text = QTextEdit()
    text.setReadOnly(True)
    text.setPlainText("\n\n".join(entries) or tr("Nenhuma pista guardada."))
    layout.addWidget(text)
    close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.rejected.connect(dialog.reject)
    layout.addWidget(close)
    dialog.exec()
    dialog.deleteLater()
