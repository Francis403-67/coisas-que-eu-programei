from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QTabWidget, QVBoxLayout,
)

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr


class ProjectsDialog(ThemedDialog):
    """A project groups references to existing local items."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Projetos"))
        self.resize(540, 420)
        self.db = parent.database.connection
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.projects = QComboBox()
        row.addWidget(self.projects, 1)
        create = QPushButton(tr("Novo projeto"))
        create.clicked.connect(self.create_project)
        row.addWidget(create)
        layout.addLayout(row)
        instructions = QLabel(tr("Marque os itens do projeto. Dê dois cliques para abrir."))
        instructions.setWordWrap(True)
        layout.addWidget(instructions)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar mensagens e prompts do projeto"))
        self.search.textChanged.connect(self.refresh)
        layout.addWidget(self.search)
        tabs = QTabWidget()
        self.lists = {}
        for key, title in (("chats", "Conversas"), ("personas", "Personas"), ("prompts", "Prompts")):
            widget = QListWidget()
            widget.itemChanged.connect(lambda item, kind=key: self.change_member(kind, item))
            widget.itemDoubleClicked.connect(lambda item, kind=key: self.open_member(kind, item))
            self.lists[key] = widget
            tabs.addTab(widget, tr(title))
        layout.addWidget(tabs)
        self.projects.currentIndexChanged.connect(self.refresh)
        self.reload()

    def reload(self, selected=None):
        self.projects.blockSignals(True)
        self.projects.clear()
        for project in self.db.execute("SELECT id, name FROM projects ORDER BY name COLLATE NOCASE"):
            self.projects.addItem(project["name"], project["id"])
        self.projects.setCurrentIndex(self.projects.findData(selected) if selected is not None else 0)
        self.projects.blockSignals(False)
        self.refresh()

    def create_project(self):
        name, ok = QInputDialog.getText(self, tr("Novo projeto"), tr("Nome"))
        if ok and name.strip():
            with self.db:
                cursor = self.db.execute("INSERT INTO projects(name) VALUES (?)", (name.strip(),))
            self.reload(cursor.lastrowid)

    def refresh(self):
        project = self.projects.currentData()
        term = self.search.text().strip().casefold()
        for kind, query in (
            ("chats", "SELECT id, title AS name FROM chats ORDER BY title COLLATE NOCASE"),
            ("personas", "SELECT id, name FROM persona_templates ORDER BY name COLLATE NOCASE"),
            ("prompts", "SELECT id, name, body FROM saved_prompts ORDER BY name COLLATE NOCASE"),
        ):
            widget = self.lists[kind]
            widget.blockSignals(True)
            widget.clear()
            if project is not None:
                linked = {
                    row[0] for row in self.db.execute(
                        f"SELECT item_id FROM project_{kind} WHERE project_id = ?", (project,)
                    )
                }
                for record in self.db.execute(query):
                    message_id = None
                    label = record["name"]
                    body = record["body"] if kind == "prompts" else ""
                    if term:
                        if record["id"] not in linked:
                            continue
                        if kind == "chats":
                            messages = self.parentWidget().database.list_messages(record["id"])
                            match = next((row for row in messages if term in row["content"].casefold()), None)
                            if match:
                                body = match["content"]
                                message_id = match["id"]
                        if term not in label.casefold() and term not in body.casefold():
                            continue
                        if body:
                            offset = max(0, body.casefold().find(term) - 18)
                            label += "\n" + " ".join(body[offset:offset + 90].split())
                    item = QListWidgetItem(label)
                    item.setData(257, message_id)
                    item.setData(Qt.ItemDataRole.UserRole, record["id"])
                    item.setCheckState(Qt.CheckState.Checked if record["id"] in linked else Qt.CheckState.Unchecked)
                    widget.addItem(item)
            widget.blockSignals(False)

    def change_member(self, kind, item):
        params = self.projects.currentData(), item.data(Qt.ItemDataRole.UserRole)
        with self.db:
            if item.checkState() == Qt.CheckState.Checked:
                self.db.execute(f"INSERT OR IGNORE INTO project_{kind} VALUES (?, ?)", params)
            else:
                self.db.execute(f"DELETE FROM project_{kind} WHERE project_id = ? AND item_id = ?", params)

    def open_member(self, kind, item):
        item_id = item.data(Qt.ItemDataRole.UserRole)
        window = self.parentWidget()
        self.accept()
        if kind == "chats":
            window.chat_search.clear()
            for index in range(window.chat_list.count()):
                entry = window.chat_list.item(index)
                if entry.data(256) == item_id:
                    window.chat_list.setCurrentItem(entry)
                    window.open_chat(entry)
                    if item.data(257) is not None:
                        window.jump_to_message(item.data(257))
                    break
        elif kind == "personas":
            template = next((entry for entry in window.database.list_persona_templates() if entry["id"] == item_id), None)
            if template:
                window.create_chat_from_persona(template)
        else:
            prompt = self.db.execute("SELECT body FROM saved_prompts WHERE id = ?", (item_id,)).fetchone()
            if prompt:
                window.insert_dashboard_prompt(prompt["body"])
