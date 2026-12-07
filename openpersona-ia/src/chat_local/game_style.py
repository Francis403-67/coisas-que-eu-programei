from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import QComboBox, QLabel

from chat_local.i18n import tr


def difficulty_selector(description: str) -> QComboBox:
    combo = QComboBox()
    combo.setAccessibleName(tr("Dificuldade"))
    for value, label in (("easy", "Fácil"), ("normal", "Normal"), ("hard", "Difícil")):
        combo.addItem(tr(label), value)
    combo.setCurrentIndex(combo.findData("normal"))
    combo.setToolTip(tr("A dificuldade vale a partir da próxima partida.") + "\n" + tr(description))
    return combo


def style_game(dialog, layout, symbol, background, panel, ink, accent, contrast, border):
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    title = QLabel(f"{symbol}   {dialog.windowTitle()}")
    title.setObjectName("gameTitle")
    title.setWordWrap(True)
    layout.addWidget(title)
    dialog.setObjectName("game")
    dialog.setStyleSheet(f"""
        QDialog#game {{ background: {background}; }}
        #game QLabel, #game QCheckBox {{ color: {ink}; background: transparent; }}
        #game QLabel#gameTitle {{
            color: {accent}; font-size: 21px; font-weight: bold; padding-bottom: 5px;
            border-bottom: 2px solid {accent};
        }}
        #game QPushButton, #game QComboBox, #game QLineEdit,
        #game QTextEdit, #game QPlainTextEdit, #game QListWidget {{
            background: {panel}; color: {ink}; border: 1px solid {border};
            border-radius: 7px; padding: 7px; selection-background-color: {accent};
            selection-color: {contrast}; placeholder-text-color: {ink};
        }}
        #game QComboBox {{ padding-right: 24px; }}
        #game QComboBox QAbstractItemView {{ background: {panel}; color: {ink}; }}
        #game QPushButton {{ font-weight: bold; padding: 8px 12px; }}
        #game QPushButton#primary {{ background: {accent}; color: {contrast}; }}
        #game QPushButton:disabled, #game QPushButton#primary:disabled {{
            background: {background}; color: {ink}; border: 1px dashed {border}; font-weight: normal;
        }}
        #game QPushButton:enabled:hover, #game QPushButton:focus,
        #game QLineEdit:focus, #game QComboBox:focus {{ border: 2px solid {accent}; }}
        #game QPushButton#primary:focus, #game QPushButton#primary:hover {{ border: 2px solid {ink}; }}
        #game QTextEdit, #game QPlainTextEdit {{ padding: 10px; font-size: 15px; }}
    """)


def door_icon(symbol: str, color: str) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setPen(QColor(color))
    font = QFont("DejaVu Sans")
    font.setPixelSize(26)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, symbol)
    painter.end()
    icon = QIcon(pixmap)
    icon.addPixmap(pixmap, QIcon.Mode.Disabled)
    return icon
