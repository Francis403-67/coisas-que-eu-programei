import json
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from chat_local.i18n import tr
from chat_local.database import APPEARANCE_OPTIONS, DEFAULT_APPEARANCE_SETTINGS


THEMES = {
    "system": ("Seguir o sistema", None),
    "light": ("Claro", ("#f4f6f9", "#ffffff", "#20242b", "#cbd2dc")),
    "dark": ("Escuro", ("#1f2329", "#292f38", "#f3f4f6", "#454d59")),
    "midnight": ("Meia-noite", ("#111827", "#1b263d", "#e5eefc", "#394966")),
    "sepia": ("Sépia", ("#ede1ca", "#faf2e3", "#3d2c20", "#caba9c")),
    "forest": ("Floresta", ("#172620", "#22382f", "#e4f3e9", "#416151")),
}

# Espaçamento, margem externa, altura do editor, tamanho do ícone e
# preenchimento vertical dos controles, em pixels.
DENSITIES = {
    "compact": ("Compacto", (4, 8, 72, 24, 3)),
    "comfortable": ("Confortável", (6, 9, 90, 32, 6)),
    "spacious": ("Espaçoso", (7, 11, 98, 36, 6)),
}


def accent_color(value: str) -> QColor:
    color = QColor(value)
    return color if color.isValid() else QColor(DEFAULT_APPEARANCE_SETTINGS["accent_color"])


def accent_foreground(color: QColor) -> str:
    def linear(channel):
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    luminance = (
        0.2126 * linear(color.redF())
        + 0.7152 * linear(color.greenF())
        + 0.0722 * linear(color.blueF())
    )
    return "#000000" if luminance > 0.179 else "#ffffff"


def window_styles(settings: dict[str, str]) -> str:
    accent = accent_color(settings["accent_color"])
    highlight = accent.name()
    highlight_text = accent_foreground(accent)
    _, colors = THEMES[settings["theme"]]
    _, (_, _, _, _, padding) = DENSITIES[settings["density"]]
    theme_styles = ""
    if colors is not None:
        background, surface, text, border = colors
        surface_color = QColor(surface)
        text_color = QColor(text)
        disabled_text = QColor.fromRgbF(
            (surface_color.redF() + text_color.redF()) / 2,
            (surface_color.greenF() + text_color.greenF()) / 2,
            (surface_color.blueF() + text_color.blueF()) / 2,
        ).name()
        theme_styles = f"""
            QMainWindow#chatWindow, QDialog, QMenu {{
                background-color: {background};
                color: {text};
            }}
            QLabel, QCheckBox {{ color: {text}; }}
            QLineEdit, QTextEdit, QComboBox, QAbstractSpinBox, QListWidget,
            QComboBox QAbstractItemView, QPushButton, QTabWidget::pane {{
                background-color: {surface};
                color: {text};
                border: 1px solid {border};
                border-radius: 5px;
            }}
            QTabBar::tab {{
                background-color: {surface};
                color: {text};
                padding: 6px 10px;
            }}
            QTabBar::tab:selected {{
                background-color: {highlight};
                color: {highlight_text};
            }}
            QLineEdit, QTextEdit, QComboBox, QAbstractSpinBox, QListWidget {{
                padding: {max(2, padding - 1)}px;
            }}
            QPushButton:disabled {{
                color: {disabled_text};
            }}
        """
    if colors is None:
        background, surface, text, border = (
            "palette(window)", "palette(base)", "palette(window-text)", "palette(mid)",
        )
        disabled_text = "palette(mid)"
    dialog_surfaces = (
        "QLineEdit", "QTextEdit", "QPlainTextEdit", "QComboBox",
        "QAbstractSpinBox", "QAbstractItemView", "QScrollArea",
    )
    dialog_fields = ", ".join(f"QDialog#appDialog {field}" for field in dialog_surfaces)
    # These selectors apply only to the app's dialogs with shared appearance.
    dialog_styles = f"""
        {dialog_fields} {{
            background-color: {surface};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
            selection-background-color: {highlight};
            selection-color: {highlight_text};
        }}
        QDialog#appDialog QLineEdit, QDialog#appDialog QTextEdit,
        QDialog#appDialog QPlainTextEdit, QDialog#appDialog QComboBox,
        QDialog#appDialog QAbstractSpinBox {{
            padding: {max(2, padding - 1)}px;
        }}
        QDialog#appDialog QLineEdit:focus, QDialog#appDialog QTextEdit:focus,
        QDialog#appDialog QPlainTextEdit:focus, QDialog#appDialog QComboBox:focus,
        QDialog#appDialog QAbstractSpinBox:focus {{
            border-color: {highlight};
        }}
        QDialog#appDialog QLabel, QDialog#appDialog QCheckBox {{
            color: {text};
        }}
        QDialog#appDialog QHeaderView::section {{
            background-color: {background};
            color: {text};
            border: 0;
            border-bottom: 1px solid {border};
            padding: {padding}px 8px;
        }}
        QDialog#appDialog QTableView {{
            gridline-color: {border};
        }}
        QDialog#appDialog QPushButton {{
            background-color: {surface};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
        }}
        QDialog#appDialog QPushButton:hover:enabled,
        QDialog#appDialog QPushButton:focus {{
            border-color: {highlight};
        }}
        QDialog#appDialog QPushButton:disabled,
        QDialog#appDialog QLineEdit:disabled,
        QDialog#appDialog QPlainTextEdit:disabled,
        QDialog#appDialog QComboBox:disabled,
        QDialog#appDialog QAbstractSpinBox:disabled {{
            color: {disabled_text};
        }}
        QDialog#appDialog QPushButton[primaryAction="true"]:enabled {{
            background-color: {highlight};
            color: {highlight_text};
            border: 1px solid {highlight};
        }}
        QDialog#appDialog QPushButton[primaryAction="true"]:focus {{
            border-color: {highlight_text};
        }}
        QDialog#appDialog QProgressBar {{
            background-color: {surface};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
            text-align: center;
        }}
        QDialog#appDialog QProgressBar::chunk {{
            background-color: {highlight};
        }}
    """
    return theme_styles + dialog_styles + f"""
        QPushButton {{ padding: {padding}px 10px; }}
        QWidget#chatSidebar QPushButton {{ padding: {min(padding, 5)}px 10px; }}
        QTabWidget#mainTabs::pane {{ background: transparent; border: 0; }}
        QWidget#gameCard {{
            background-color: {surface};
            border: 1px solid {border};
            border-radius: 8px;
        }}
        QPushButton#sendButton:enabled, QPushButton#newChatButton:enabled,
        QPushButton#playGameButton:enabled {{
            background-color: {highlight};
            color: {highlight_text};
            border: 1px solid {highlight};
            border-radius: 5px;
        }}
        QListWidget::item:selected, QMenu::item:selected {{
            background-color: {highlight};
            color: {highlight_text};
        }}
        QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{
            border: 1px solid {highlight};
        }}
    """


class AppearanceRoot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.background_color = None
        self.background_path = ""
        self.background = QPixmap()
        self.background_mode = "stretch"
        self.background_opacity = 1.0

    def set_appearance(self, settings: dict[str, str]):
        _, colors = THEMES[settings["theme"]]
        self.background_color = QColor(colors[0]) if colors is not None else None
        if self.background_path != settings["background_image"]:
            self.background_path = settings["background_image"]
            self.background = QPixmap(self.background_path)
        self.background_mode = settings["background_mode"]
        self.background_opacity = int(settings["background_opacity"]) / 100
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        color = self.background_color
        if color is None:
            color = self.palette().window()
        painter.fillRect(event.rect(), color)
        if self.background.isNull() or self.background_opacity == 0:
            return
        target = self.rect()
        if self.background_mode != "stretch":
            mode = (
                Qt.AspectRatioMode.KeepAspectRatio
                if self.background_mode == "contain"
                else Qt.AspectRatioMode.KeepAspectRatioByExpanding
            )
            target = QRect(QPoint(), self.background.size().scaled(target.size(), mode))
            target.moveCenter(self.rect().center())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(self.background_opacity)
        painter.drawPixmap(target, self.background, self.background.rect())


class ThemedDialog(QDialog):
    """An app dialog with the same appearance preferences as its main window."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.background_layer = AppearanceRoot(self)
        self.background_layer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.background_layer.lower()

    def apply_dialog_appearance(self, settings: dict[str, str]):
        self.background_layer.set_appearance(settings)

        font = QFont(QApplication.font())
        if settings["font_family"]:
            font.setFamily(settings["font_family"])
        font.setPointSize(int(settings["font_size"]))
        if self.font() != font:
            self.setFont(font)

        layout = self.layout()
        if layout is not None:
            _, (spacing, margin, _, _, _) = DENSITIES[settings["density"]]
            layout.setSpacing(spacing)
            layout.setContentsMargins(margin, margin, margin, margin)

    def showEvent(self, event):
        parent = self.parentWidget()
        while parent is not None and not hasattr(parent, "active_appearance_settings"):
            parent = parent.parentWidget()
        settings = parent.active_appearance_settings if parent is not None else DEFAULT_APPEARANCE_SETTINGS
        if parent is None:
            self.setStyleSheet(window_styles(settings))
        self.apply_dialog_appearance(settings)
        self.background_layer.setGeometry(self.rect())
        super().showEvent(event)

    def resizeEvent(self, event):
        self.background_layer.setGeometry(self.rect())
        super().resizeEvent(event)


class AppearanceDialog(ThemedDialog):
    preview_changed = Signal(dict)

    def __init__(self, parent, settings: dict[str, str], *, mascot_preferences=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Personalizar aparência"))
        self.resize(510, 310)
        self._loading_settings = False
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        style_tab = QWidget()
        style = QFormLayout(style_tab)
        self.theme = self.choice(style, tr("Tema"), [(key, label) for key, (label, _) in THEMES.items()])
        self.accent = QPushButton()
        self.accent.clicked.connect(self.pick_accent)
        style.addRow(tr("Cor de destaque"), self.accent)
        self.font_family = self.choice(
            style, tr("Fonte das conversas"),
            [("", tr("Padrão do sistema"))] + [(name, name) for name in QFontDatabase.families()],
        )
        self.font_size = self.number(style, tr("Tamanho do texto"), 10, 24, " pt")
        self.density = self.choice(
            style, tr("Espaçamento"), [(key, label) for key, (label, _) in DENSITIES.items()],
        )
        self.sidebar_position = self.choice(
            style, tr("Barra lateral"), [("left", tr("Esquerda")), ("right", tr("Direita"))],
        )
        tabs.addTab(style_tab, tr("Estilo"))

        background_tab = QWidget()
        background = QFormLayout(background_tab)
        self.background_path = QLineEdit()
        self.background_path.setReadOnly(True)
        self.background_path.setPlaceholderText(tr("Nenhuma imagem escolhida"))
        self.background_path.textChanged.connect(self.emit_preview)
        pick = QPushButton(tr("Escolher…"))
        pick.clicked.connect(self.pick_background)
        remove = QPushButton(tr("Remover"))
        remove.clicked.connect(self.background_path.clear)
        background_controls = QHBoxLayout()
        background_controls.addWidget(self.background_path, 1)
        background_controls.addWidget(pick)
        background_controls.addWidget(remove)
        background.addRow(tr("Imagem"), background_controls)
        self.background_mode = self.choice(background, tr("Enquadramento"), [
            ("stretch", tr("Esticar")),
            ("contain", tr("Encaixar imagem inteira")),
            ("cover", tr("Preencher sem distorcer")),
        ])
        self.background_opacity = self.number(background, tr("Opacidade da imagem"), 0, 100, "%")
        tabs.addTab(background_tab, tr("Imagem de fundo"))

        if mascot_preferences is not None:
            extras_tab = QWidget()
            extras = QFormLayout(extras_tab)
            mascot = QPushButton(tr("Preferências do mascote"))
            mascot.clicked.connect(lambda: mascot_preferences())
            extras.addRow(mascot)
            tabs.addTab(extras_tab, tr("Complementos"))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText(tr("Salvar"))
        save_button.setProperty("primaryAction", True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancelar"))
        reset = buttons.addButton(tr("Restaurar padrões"), QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(lambda: self.load_settings(DEFAULT_APPEARANCE_SETTINGS))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        theme_actions = QHBoxLayout()
        for label, action in (("Importar tema", self.import_theme), ("Exportar tema", self.export_theme)):
            button = QPushButton(tr(label))
            button.clicked.connect(action)
            theme_actions.addWidget(button)
        layout.addLayout(theme_actions)
        layout.addWidget(buttons)
        self.load_settings(settings)

    def import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Importar tema"), "", "JSON (*.json)")
        if not path:
            return
        try:
            file = Path(path)
            if file.stat().st_size > 65536:
                raise ValueError
            data = json.loads(file.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("format") != "openpersona-theme-1":
                raise ValueError
            settings = data.get("appearance")
            fields = DEFAULT_APPEARANCE_SETTINGS.keys() - {"background_image"}
            if not isinstance(settings, dict) or not all(isinstance(settings.get(key), str) for key in fields):
                raise ValueError
            if (
                any(settings[key] not in options for key, options in APPEARANCE_OPTIONS.items())
                or not QColor(settings["accent_color"]).isValid()
                or not 10 <= int(settings["font_size"]) <= 24
                or not 0 <= int(settings["background_opacity"]) <= 100
            ):
                raise ValueError
            self.load_settings({**{key: settings[key] for key in fields},
                                "background_image": self.background_path.text()})
        except (OSError, ValueError):
            QMessageBox.warning(self, tr("Importar tema"), tr("Não foi possível ler o arquivo de tema."))

    def export_theme(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Exportar tema"), "tema.json", "JSON (*.json)")
        if not path:
            return
        settings = self.values()
        settings.pop("background_image")
        try:
            if not path.lower().endswith(".json"):
                path += ".json"
            Path(path).write_text(
                json.dumps({"format": "openpersona-theme-1", "appearance": settings}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            QMessageBox.warning(self, tr("Exportar tema"), tr("Não foi possível salvar o arquivo de tema."))

    def choice(self, form: QFormLayout, label: str, options: list[tuple[str, str]]) -> QComboBox:
        combo = QComboBox()
        for key, name in options:
            combo.addItem(tr(name), key)
        combo.currentIndexChanged.connect(self.emit_preview)
        form.addRow(label, combo)
        return combo

    def number(self, form: QFormLayout, label: str, minimum: int, maximum: int, suffix: str) -> QSpinBox:
        field = QSpinBox()
        field.setRange(minimum, maximum)
        field.setSuffix(suffix)
        field.valueChanged.connect(self.emit_preview)
        form.addRow(label, field)
        return field

    def load_settings(self, settings: dict[str, str]):
        self._loading_settings = True
        for key, combo in (
            ("theme", self.theme),
            ("font_family", self.font_family),
            ("density", self.density),
            ("sidebar_position", self.sidebar_position),
            ("background_mode", self.background_mode),
        ):
            index = combo.findData(settings[key])
            if index < 0 and key == "font_family":
                combo.addItem(settings[key], settings[key])
                index = combo.count() - 1
            combo.setCurrentIndex(max(0, index))
        self.set_accent(accent_color(settings["accent_color"]))
        self.font_size.setValue(int(settings["font_size"]))
        self.background_path.setText(settings["background_image"])
        self.background_opacity.setValue(int(settings["background_opacity"]))
        self._loading_settings = False
        self.emit_preview()

    def set_accent(self, color: QColor):
        sample = QPixmap(18, 18)
        sample.fill(color)
        self.accent.setIcon(QIcon(sample))
        self.accent.setText(color.name())

    def pick_accent(self):
        color = QColorDialog.getColor(QColor(self.accent.text()), self, tr("Escolher cor de destaque"))
        if color.isValid():
            self.set_accent(color)
            self.emit_preview()

    def pick_background(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Escolher imagem de fundo"), "", tr("Imagens (*.png *.jpg *.jpeg *.bmp *.webp)"),
        )
        if path:
            if QPixmap(path).isNull():
                QMessageBox.warning(self, tr("Imagem inválida"), tr("Não foi possível carregar essa imagem."))
            else:
                self.background_path.setText(path)

    def values(self) -> dict[str, str]:
        return {
            "theme": self.theme.currentData(),
            "accent_color": self.accent.text(),
            "font_size": str(self.font_size.value()),
            "background_image": self.background_path.text(),
            "font_family": self.font_family.currentData(),
            "density": self.density.currentData(),
            "sidebar_position": self.sidebar_position.currentData(),
            "background_mode": self.background_mode.currentData(),
            "background_opacity": str(self.background_opacity.value()),
        }

    def emit_preview(self, *_):
        if not self._loading_settings:
            self.preview_changed.emit(self.values())
