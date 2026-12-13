from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.database import Database
from chat_local.mascot import official_persona


class PersonaLibrary(ThemedDialog):
    def __init__(
        self, parent, database: Database, current_name: str, current_settings: dict | None, models: list[str],
    ):
        super().__init__(parent)
        self.database = database
        self.current_name = current_name
        self.current_settings = current_settings
        self.models = models
        self.setWindowTitle(tr("Biblioteca de personas"))
        self.resize(490, 350)

        layout = QVBoxLayout(self)
        self.templates = QListWidget()
        self.templates.currentItemChanged.connect(self.update_selection)
        self.templates.itemDoubleClicked.connect(lambda _: self.accept())
        layout.addWidget(self.templates)

        self.details = QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        layout.addWidget(self.details)

        controls = QHBoxLayout()
        save = QPushButton(tr("Salvar persona do chat atual…"))
        save.setEnabled(current_settings is not None)
        save.clicked.connect(self.save_current)
        controls.addWidget(save)
        self.manage = QPushButton(tr("Gerenciar"))
        menu = QMenu(self.manage)
        menu.addAction(tr("Renomear…"), self.rename_template)
        menu.addAction(tr("Duplicar…"), self.duplicate_template)
        menu.addAction(tr("Alterar modelo preferido…"), self.change_preferred_model)
        update = menu.addAction(tr("Atualizar com as configurações do chat atual"), self.update_template)
        update.setEnabled(current_settings is not None)
        menu.addAction(tr("Excluir…"), self.delete_template)
        self.manage.setMenu(menu)
        controls.addWidget(self.manage)
        layout.addLayout(controls)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.start = buttons.addButton(tr("Criar novo chat"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.start.setDefault(True)
        self.start.setProperty("primaryAction", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.reload_templates()

    def selected_template(self) -> dict | None:
        item = self.templates.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def reload_templates(self, selected_id: int | None = None):
        self.templates.clear()
        for template in self.database.list_persona_templates():
            item = QListWidgetItem(template["name"])
            item.setData(Qt.ItemDataRole.UserRole, template)
            self.templates.addItem(item)
            if template["id"] == selected_id:
                self.templates.setCurrentItem(item)
        if self.database.get_mascot_settings().visible:
            official = QListWidgetItem(tr("Persona 67 (oficial)"))
            official.setData(Qt.ItemDataRole.UserRole, official_persona())
            self.templates.addItem(official)
        if self.templates.currentItem() is None and self.templates.count():
            self.templates.setCurrentRow(0)
        self.update_selection()

    def update_selection(self, *_):
        template = self.selected_template()
        self.start.setEnabled(template is not None)
        self.manage.setEnabled(template is not None and not template.get("official"))
        if template is None:
            self.details.setText(tr("Salve a persona de um chat para reutilizá-la em novas conversas."))
            return
        if template.get("official"):
            self.details.setText(tr("Mascote oficial. Escolha um modelo instalado ao abrir a conversa."))
            return
        settings = template["settings"]
        prompt = settings["system_prompt"]
        summary = prompt[:180] + "…" if len(prompt) > 180 else prompt
        self.details.setText(
            tr("Modelo preferido: {model} · Temperatura {temperature:g}").format(**settings)
            + "\n" + summary
        )

    def prompt_name(self, title: str, initial_name: str) -> str:
        name, accepted = QInputDialog.getText(self, title, tr("Nome da persona"), text=initial_name)
        if accepted and not name.strip():
            QMessageBox.information(self, title, tr("Digite um nome para a persona."))
        return name.strip() if accepted else ""

    def prompt_model(self, initial_model: str) -> str:
        models = list(dict.fromkeys([*self.models, initial_model]))
        model, accepted = QInputDialog.getItem(
            self, tr("Modelo preferido"), tr("Selecione ou digite o nome do modelo Ollama:"),
            models, models.index(initial_model), True,
        )
        if accepted and not model.strip():
            QMessageBox.information(self, tr("Modelo preferido"), tr("Digite ou selecione um modelo."))
        return model.strip() if accepted else ""

    def save_current(self):
        if self.current_settings is None:
            return
        name = self.prompt_name(tr("Salvar na biblioteca"), self.current_name)
        if name:
            model = self.prompt_model(self.current_settings["model"])
            if model:
                settings = {**self.current_settings, "model": model}
                self.reload_templates(self.database.save_persona_template(name, settings))

    def change_preferred_model(self):
        template = self.selected_template()
        if template is None:
            return
        model = self.prompt_model(template["settings"]["model"])
        if model:
            settings = {**template["settings"], "model": model}
            self.reload_templates(
                self.database.save_persona_template(template["name"], settings, template["id"])
            )

    def rename_template(self):
        template = self.selected_template()
        if template is None:
            return
        name = self.prompt_name(tr("Renomear persona"), template["name"])
        if name:
            self.reload_templates(
                self.database.save_persona_template(name, template["settings"], template["id"])
            )

    def duplicate_template(self):
        template = self.selected_template()
        if template is None:
            return
        name = self.prompt_name(tr("Duplicar persona"), f'{template["name"]} (cópia)')
        if name:
            self.reload_templates(self.database.save_persona_template(name, template["settings"]))

    def update_template(self):
        template = self.selected_template()
        if template is None or self.current_settings is None:
            return
        answer = QMessageBox.question(
            self, tr("Atualizar persona"), f'Usar as configurações do chat atual em {template["name"]}?',
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.reload_templates(
                self.database.save_persona_template(
                    template["name"],
                    {**self.current_settings, "model": template["settings"]["model"]},
                    template["id"],
                )
            )

    def delete_template(self):
        template = self.selected_template()
        if template is None:
            return
        answer = QMessageBox.question(
            self, tr("Excluir persona"), f'Excluir {template["name"]} da biblioteca?',
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.database.delete_persona_template(template["id"])
            self.reload_templates()
