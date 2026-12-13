from dataclasses import replace

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QMenu, QPushButton, QSplashScreen, QVBoxLayout,
)

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.mascot_model import MASCOT_TITLE, NAME, PERSONALITY, PORTRAIT_PATH, STATES, MascotSettings
from chat_local.mascot_view import MascotView


ALIGNMENTS = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
}


def official_persona(model=""):
    return {
        "name": NAME,
        "official": True,
        "settings": {"model": model, "system_prompt": tr(PERSONALITY),
                     "temperature": .7, "icon_path": str(PORTRAIT_PATH)},
    }


def mascot_splash():
    image = QPixmap(str(PORTRAIT_PATH))
    if image.isNull():
        return None
    image = image.scaled(200, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    palette = QApplication.palette()
    canvas = QPixmap(290, 240)
    canvas.fill(palette.color(QPalette.ColorRole.Window))
    painter = QPainter(canvas)
    painter.drawPixmap((canvas.width() - image.width()) // 2, 9, image)
    painter.end()
    splash = QSplashScreen(canvas)
    splash.showMessage(tr("Carregando OPENpersona.ia…"), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                       palette.color(QPalette.ColorRole.WindowText))
    splash.show()
    return splash


class MascotController(QObject):
    settings_changed = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.settings = window.database.get_mascot_settings()
        self.views = {}

    def attach(self, key, layout):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        view = MascotView()
        view.activated.connect(lambda: self.menu(view))
        row.addWidget(view, 1, ALIGNMENTS[self.settings.position])
        self.views[key] = view, row
        self.apply_view(key)

    def apply_view(self, key):
        view, layout = self.views[key]
        visible = self.settings.visible and (key != "chat" or self.settings.chat)
        if not visible:
            view.hide()
            view.release_graphics()
        view.apply(self.settings)
        layout.setAlignment(view, ALIGNMENTS[self.settings.position])
        if visible:
            view.show()

    def apply(self, settings):
        self.settings = settings
        self.window.database.save_mascot_settings(settings)
        for key in self.views:
            self.apply_view(key)
        self.settings_changed.emit(settings)

    def auxiliary_view(self, parent, size):
        view = MascotView(parent)
        view.presentation_size = size
        view.activated.connect(lambda: self.menu(view))
        self.settings_changed.connect(view.apply_visibility)
        view.apply_visibility(self.settings)
        return view

    def state(self, state):
        for view, _ in self.views.values():
            view.set_state(state)

    def preferences(self, *, test=False):
        dialog = MascotDialog(self.window, self.settings)
        if test:
            dialog.preview.set_state("wave")
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.apply(dialog.settings())
        finally:
            dialog.preview.release_graphics()
            dialog.deleteLater()

    def feature(self, which):
        dialog = MascotInfoDialog(self.window, self, which)
        try:
            dialog.exec()
        finally:
            dialog.view.release_graphics()
            dialog.deleteLater()

    def converse(self):
        window = self.window
        models = window.installed_models
        if not models:
            models = window.open_model_manager() or window.installed_models
        if not models:
            return
        model = window.model_combo.currentText()
        if len(models) > 1:
            index = models.index(model) if model in models else 0
            model, accepted = QInputDialog.getItem(
                window, tr("Conversar com Persona 67"), tr("Modelo do Ollama"), models, index, False,
            )
            if not accepted:
                return
        else:
            model = models[0]
        window.tabs.setCurrentWidget(window.chat_tab)
        template = official_persona(model)
        window.create_chat(template["name"], **template["settings"])

    def games(self):
        self.window.tabs.setCurrentWidget(self.window.games_tab)

    def menu(self, view):
        menu = QMenu(view)
        menu.addAction(tr("Conversar com Persona 67"), self.converse)
        menu.addAction(tr("Conhecer o aplicativo"), lambda: self.feature("intro"))
        menu.addAction(tr("Aprender a criar uma persona"), lambda: self.feature("persona"))
        menu.addAction(tr("Abrir os jogos"), self.games)
        menu.addAction(tr("Gerenciar modelos"), lambda: self.window.open_model_manager())
        menu.addAction(tr("Testar animações"), lambda: self.preferences(test=True))
        menu.addAction(tr("Ocultar mascote"), self.hide)
        menu.exec(view.mapToGlobal(view.rect().bottomLeft()))
        menu.deleteLater()

    def hide(self):
        self.apply(replace(self.settings, visible=False))

    def release(self):
        for view, _ in self.views.values():
            view.release_graphics()


class MascotDialog(ThemedDialog):
    def __init__(self, parent, current):
        super().__init__(parent)
        self.setWindowTitle(tr("Mascote") + " · " + NAME)
        self.resize(590, 495)
        root = QVBoxLayout(self)
        self.preview = MascotView(self)
        root.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.fallback_label = QLabel(tr("Visualização 3D indisponível. Imagem estática em uso."))
        self.fallback_label.setWordWrap(True)
        self.fallback_label.hide()
        root.addWidget(self.fallback_label)
        self.preview.render_failed.connect(self.update_preview)
        form = QFormLayout()
        root.addLayout(form)
        self.visible = QCheckBox(tr("Mostrar mascote"))
        self.animated = QCheckBox(tr("Ativar animações"))
        self.chat_view = QCheckBox(tr("Mostrar na conversa"))
        for checkbox in (self.visible, self.animated, self.chat_view):
            checkbox.toggled.connect(self.update_preview)
            form.addRow(checkbox)
        self.size = self.choice(form, "Tamanho do mascote", ((96, "Pequeno"), (136, "Médio"), (184, "Grande")))
        self.position = self.choice(form, "Posição do mascote",
                                    (("left", "Esquerda"), ("center", "Centro"), ("right", "Direita")))
        self.mode = self.choice(form, "Representação", (("2d", "2D"), ("3d", "3D")))
        self.fps = self.choice(form, "Frequência da animação", ((30, "30 FPS"), (15, "Econômico (15 FPS)")))
        controls = QHBoxLayout()
        self.animation = QComboBox()
        self.animation.setAccessibleName(tr("Testar animações"))
        for state, label in STATES.items():
            self.animation.addItem(tr(label), state)
        controls.addWidget(self.animation, 1)
        self.play = QPushButton(tr("Testar animações"))
        self.play.clicked.connect(self.test_animation)
        controls.addWidget(self.play)
        form.addRow(controls)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        restore = buttons.addButton(tr("Restaurar padrões"), QDialogButtonBox.ButtonRole.ResetRole)
        restore.clicked.connect(lambda: self.load(MascotSettings()))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.load(current)

    def choice(self, form, title, options):
        widget = QComboBox()
        for value, label in options:
            widget.addItem(tr(label), value)
        widget.currentIndexChanged.connect(self.update_preview)
        form.addRow(tr(title), widget)
        return widget

    def load(self, settings):
        self.visible.setChecked(settings.visible)
        self.animated.setChecked(settings.animated)
        self.chat_view.setChecked(settings.chat)
        for widget, value in ((self.size, settings.size), (self.position, settings.position),
                              (self.mode, settings.view), (self.fps, settings.fps)):
            widget.setCurrentIndex(widget.findData(value))
        self.update_preview()

    def settings(self):
        return MascotSettings(self.visible.isChecked(), self.animated.isChecked(), self.size.currentData(),
                              self.position.currentData(), self.mode.currentData(), self.fps.currentData(),
                              self.chat_view.isChecked())

    def update_preview(self):
        self.preview.apply(self.settings())
        is_3d = self.mode.currentData() == "3d"
        can_render = self.preview.wants_3d()
        self.fallback_label.setVisible(is_3d and not can_render)
        self.play.setEnabled(self.animated.isChecked() and can_render)

    def test_animation(self):
        self.preview.set_state(self.animation.currentData())


class MascotInfoDialog(ThemedDialog):
    def __init__(self, parent, controller, which):
        super().__init__(parent)
        self.setWindowTitle(tr({"about": "Sobre o OPENpersona.ia", "intro": "Primeiros passos",
                                "persona": "Aprender a criar uma persona"}[which]))
        self.resize(495, 390)
        layout = QVBoxLayout(self)
        self.view = controller.auxiliary_view(self, 144)
        self.view.set_state("greet")
        layout.addWidget(self.view, alignment=Qt.AlignmentFlag.AlignHCenter)
        enabled = controller.settings.visible
        if enabled:
            layout.addWidget(QLabel(MASCOT_TITLE), alignment=Qt.AlignmentFlag.AlignHCenter)
        info = {
            "about": "O Persona 67 é o mascote do OPENpersona.ia, um aplicativo de conversas e jogos com modelos locais do Ollama.",
            "intro": "Abra Gerenciar modelos para escolher um modelo do Ollama. Selecione o modelo e crie um chat na aba Chat. Na aba Jogos, escolha um jogo ou experimente o OpenPersona Society.",
            "persona": "Crie uma conversa e abra Persona para editar nome, avatar e instruções. Depois, em Ferramentas, use Salvar persona para reutilizá-la na biblioteca.",
        }
        description = info[which]
        if which == "about" and not enabled:
            description = "OPENpersona.ia é um aplicativo de conversas e jogos com modelos locais do Ollama."
        body = QLabel(tr(description))
        body.setWordWrap(True)
        layout.addWidget(body)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        launch, label = ((controller.converse, "Conversar com Persona 67") if which == "about" else
                         (lambda: parent.open_model_manager(), "Gerenciar modelos") if which == "intro" else
                         (parent.open_persona_library, "Biblioteca de personas"))
        if which != "about" or enabled:
            open_tool = buttons.addButton(tr(label), QDialogButtonBox.ButtonRole.ActionRole)
            open_tool.clicked.connect(lambda: (self.accept(), launch()))
        layout.addWidget(buttons)
