from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr


def confirm_history_change(parent, title, action, details, option=None):
    dialog = ThemedDialog(parent)
    dialog.setWindowTitle(tr(title))
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    explanation = QLabel(tr(details))
    explanation.setWordWrap(True)
    layout.addWidget(explanation)
    if option is not None:
        layout.addWidget(option)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancelar"))
    accept = buttons.addButton(tr(action), QDialogButtonBox.ButtonRole.AcceptRole)
    accept.setProperty("primaryAction", True)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()


def confirm_context_reset(parent, can_clear_memory):
    memory = None
    if can_clear_memory:
        memory = QCheckBox(tr("Apagar a memória persistente de todos os chats vinculados à persona"))
    accepted = confirm_history_change(
        parent, "Reiniciar comportamento", "Reiniciar contexto",
        "A próxima geração começará com as instruções da persona e contexto novo. "
        "As mensagens antigas continuarão no histórico.", memory,
    )
    return bool(memory and memory.isChecked()) if accepted else None


def confirm_message_deletion(parent):
    scope = QComboBox()
    scope.setAccessibleName(tr("Mensagens a excluir"))
    for label, value in (
        ("Excluir somente esta mensagem", "only"),
        ("Excluir esta mensagem e todas as posteriores", "later"),
        ("Limpar todas as mensagens da conversa", "all"),
    ):
        scope.addItem(tr(label), value)
    accepted = confirm_history_change(
        parent, "Excluir mensagem", "Excluir",
        "Escolha as mensagens para excluir. A persona será preservada. Backups já exportados conservam os dados anteriores.",
        scope,
    )
    return scope.currentData() if accepted else None
