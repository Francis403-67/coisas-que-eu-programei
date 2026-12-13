from PySide6.QtWidgets import QDialogButtonBox, QLabel, QMessageBox, QPushButton, QVBoxLayout

from chat_local.appearance import ThemedDialog
from chat_local.guardian import CATEGORY_LABELS
from chat_local.i18n import tr


class GuardianDialog(ThemedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("OpenPersona Guardian")
        self.resize(510, 375)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Proteções essenciais sempre ativas")))
        details = QLabel(tr("O Guardian aplica regras prioritárias e avalia o texto localmente antes de exibi-lo. "
                            "Se detectar um problema, faz uma tentativa de correção."))
        details.setWordWrap(True)
        layout.addWidget(details)
        layout.addWidget(QLabel(tr("Comportamentos monitorados")))
        layout.addWidget(QLabel("\n".join("• " + tr(label) for label in CATEGORY_LABELS.values())))
        self.counters = QLabel()
        layout.addWidget(self.counters)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        clear = buttons.addButton(tr("Limpar estatísticas locais"), QDialogButtonBox.ButtonRole.ActionRole)
        clear.clicked.connect(self.clear_statistics)
        restart = QPushButton(tr("Reiniciar comportamento"))
        restart.setEnabled(parent.chat_id is not None)
        restart.clicked.connect(self.restart)
        buttons.addButton(restart, QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(buttons)
        parent.guardian_event.connect(self.refresh)
        self.refresh()

    def refresh(self, _outcome=None):
        counts = self.parent().database.guardian_statistics()
        self.counters.setText(tr("Respostas corrigidas: {corrected} · Bloqueadas: {blocked}").format(**counts))

    def clear_statistics(self):
        if QMessageBox.question(
            self, "OpenPersona Guardian", tr("Limpar os contadores locais do Guardian?"),
        ) == QMessageBox.StandardButton.Yes:
            self.parent().database.clear_guardian_statistics()
            self.refresh()

    def restart(self):
        self.reject()
        self.parent().reset_persona_context()
