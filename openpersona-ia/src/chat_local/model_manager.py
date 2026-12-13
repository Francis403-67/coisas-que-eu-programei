from PySide6.QtCore import QLocale, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


def format_model_size(size: int | None) -> str:
    if type(size) is not int or size < 0:
        return tr("Indisponível")
    for unit, factor in (("GB", 10**9), ("MB", 10**6), ("KB", 10**3)):
        if size >= factor:
            return QLocale().toString(size / factor, "f", 1) + f" {unit}"
    return f"{size} B"


class ModelTask(QThread):
    progress = Signal(dict)

    def __init__(self, parent, client: OllamaClient, model: str | None):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.downloaded = False
        self.models = None
        self.error = ""

    def run(self):
        try:
            if self.model is not None:
                for event in self.client.pull_model(self.model):
                    self.progress.emit(event)
                self.downloaded = True
            self.models = self.client.list_model_details()
        except OllamaError as exc:
            self.error = tr(str(exc))


class ModelManagerDialog(ThemedDialog):
    mascot_activity = Signal(str)

    def __init__(self, parent, client: OllamaClient):
        super().__init__(parent)
        self.client = client
        self.models = None
        self.task = None
        self.setWindowTitle(tr("Gerenciador de modelos"))
        self.resize(540, 360)

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("Modelo instalado"), tr("Tamanho")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

        download_row = QHBoxLayout()
        self.model_name = QLineEdit()
        self.model_name.setAccessibleName(tr("Nome do modelo no Ollama"))
        self.model_name.setPlaceholderText(tr("Ex.: qwen3.5:2b"))
        self.model_name.textChanged.connect(self.update_buttons)
        self.model_name.returnPressed.connect(self.download)
        download_row.addWidget(self.model_name, 1)
        self.download_button = QPushButton(tr("Baixar"))
        self.download_button.setProperty("primaryAction", True)
        self.download_button.clicked.connect(self.download)
        download_row.addWidget(self.download_button)
        layout.addLayout(download_row)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        status_row = QHBoxLayout()
        status_row.addWidget(self.status, 1)
        self.mascot_view = None
        if getattr(parent, "mascot", None):
            self.mascot_view = parent.mascot.auxiliary_view(self, 88)
            status_row.addWidget(self.mascot_view)
        layout.addLayout(status_row)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        self.close_button.setText(tr("Fechar"))
        self.refresh_button = buttons.addButton(tr("Atualizar lista"), QDialogButtonBox.ButtonRole.ActionRole)
        self.refresh_button.clicked.connect(lambda: self.start_task())
        layout.addWidget(buttons)
        self.start_task()

    def update_buttons(self):
        idle = self.task is None
        self.download_button.setEnabled(idle and bool(self.model_name.text().strip()))
        self.refresh_button.setEnabled(idle)
        self.close_button.setEnabled(idle)

    def download(self):
        if self.download_button.isEnabled():
            self.start_task(self.model_name.text().strip())

    def start_task(self, model: str | None = None):
        if self.task is not None:
            return
        self.task = ModelTask(self, self.client, model)
        self.task.progress.connect(self.show_progress)
        self.task.finished.connect(self.finish_task)
        self.update_buttons()
        self.progress.setVisible(model is not None)
        self.progress.setRange(0, 0)
        self.status.setText(tr("Baixando {model}…").format(model=model) if model else tr("Carregando modelos…"))
        if self.mascot_view is not None:
            self.mascot_view.set_state("loading")
        self.task.start()

    def show_progress(self, event: dict):
        completed, total = event.get("completed"), event.get("total")
        if type(completed) is int and type(total) is int and total > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(max(0, min(100, completed * 100 // total)))
        else:
            self.progress.setRange(0, 0)
        status = str(event.get("status", ""))
        if status.startswith("pulling"):
            status = tr("Baixando arquivos do modelo…")
        elif status == "success":
            status = tr("Atualizando lista de modelos…")
        else:
            status = tr("Preparando ou verificando o modelo…")
        self.status.setText(status)

    def finish_task(self):
        task = self.task
        self.task = None
        self.update_buttons()
        self.progress.hide()
        if task.models is not None:
            self.models = task.models
            self.table.setRowCount(len(self.models))
            for row, (name, size) in enumerate(self.models):
                self.table.setItem(row, 0, QTableWidgetItem(name))
                self.table.setItem(row, 1, QTableWidgetItem(format_model_size(size)))
        if task.downloaded:
            self.model_name.clear()
            message = tr("{model} baixado.").format(model=task.model)
            if task.error:
                message += f' {tr("Falha ao atualizar a lista.")} {task.error}'
        elif task.error:
            message = task.error
        elif not self.models:
            message = tr("Nenhum modelo instalado.")
        else:
            message = ""
        self.status.setText(message)
        state = "celebrate" if task.downloaded else "tilt" if task.error else "idle"
        if self.mascot_view is not None:
            self.mascot_view.set_state(state)
        if state != "idle":
            self.mascot_activity.emit(state)
        task.deleteLater()

    def done(self, result):
        if self.mascot_view is not None:
            self.mascot_view.release_graphics()
        super().done(result)

    def reject(self):
        if self.task is None:
            super().reject()
