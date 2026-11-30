import base64
import html
import json
import re
import shutil
import sys
from threading import Event
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QSize, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QInputDialog,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from chat_local.database import Database
from chat_local.export import attachment_display_name, format_chat_export
from chat_local.ollama import OllamaClient, OllamaError


DEFAULT_RESPONSE_INSTRUCTION = (
    "Responda de forma direta, clara e concisa. Use apenas os detalhes necessários "
    "para resolver o pedido. Não repita a pergunta nem ideias que já explicou; "
    "evite rodeios, introduções desnecessárias, frases de preenchimento e comentários "
    "sobre o próprio processo. Se precisar de informação, faça uma pergunta objetiva. "
    "Quando já tiver respondido, encerre."
)


def _has_repeated_thinking_loop(text: str) -> bool:
    sentences = [
        re.sub(r"\s+", " ", sentence).strip()
        for sentence in re.split(r"[.!?\n]+", text.casefold())
        if len(sentence.strip()) >= 20
        and len(re.findall(r"\w+", sentence)) >= 4
    ]
    sentence_counts = {}
    for sentence in sentences:
        sentence_counts[sentence] = sentence_counts.get(sentence, 0) + 1
        if sentence_counts[sentence] >= 3:
            return True

    words = re.findall(r"\w+", text.casefold())[-240:]
    max_phrase_length = min(32, len(words) // 3)
    for phrase_length in range(6, max_phrase_length + 1):
        for start in range(len(words) - phrase_length * 3 + 1):
            phrase = words[start : start + phrase_length]
            second = start + phrase_length
            third = second + phrase_length
            if (
                phrase == words[second : second + phrase_length]
                and phrase == words[third : third + phrase_length]
            ):
                return True
    return False


class ChatWorker(QObject):
    chunk_received = Signal(str)
    thinking_received = Signal(str)
    finished = Signal(str, str)
    cancelled = Signal(str, str, str)
    failed = Signal(str)

    def __init__(
        self,
        client: OllamaClient,
        model: str,
        messages: list[dict],
        temperature: float,
        fast_mode: bool = False,
    ):
        super().__init__()
        self.client = client
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.fast_mode = fast_mode
        self._cancel_event = Event()
        self._cancel_reason = ""

    def cancel(self, reason: str = "user"):
        if not self._cancel_event.is_set():
            self._cancel_reason = reason
        self._cancel_event.set()
        self.client.cancel_current_request()

    def run(self):
        try:
            answer = []
            thinking = []
            last_thinking_check = 0
            thinking_length = 0
            for event_type, chunk in self.client.stream_chat_events(
                self.model,
                self.messages,
                self.temperature,
                self._cancel_event,
                think=False if self.fast_mode else None,
            ):
                if event_type == "thinking":
                    thinking.append(chunk)
                    thinking_length += len(chunk)
                    self.thinking_received.emit(chunk)
                    if thinking_length - last_thinking_check >= 128:
                        last_thinking_check = thinking_length
                        if _has_repeated_thinking_loop("".join(thinking)):
                            self.cancel("repetition")
                            break
                else:
                    answer.append(chunk)
                    self.chunk_received.emit(chunk)
            if self._cancel_event.is_set():
                self.cancelled.emit(
                    "".join(answer),
                    "".join(thinking),
                    self._cancel_reason or "user",
                )
                return
            self.finished.emit("".join(answer), "".join(thinking))
        except OllamaError as exc:
            if self._cancel_event.is_set():
                self.cancelled.emit(
                    "".join(answer),
                    "".join(thinking),
                    self._cancel_reason or "user",
                )
            else:
                self.failed.emit(str(exc))
        except Exception as exc:
            if self._cancel_event.is_set():
                self.cancelled.emit(
                    "".join(answer),
                    "".join(thinking),
                    self._cancel_reason or "user",
                )
            else:
                self.failed.emit(
                    f"Falha inesperada ao gerar resposta ({type(exc).__name__}): {exc}"
                )


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OPENpersona.ia")
        self.resize(1000, 700)

        self.data_dir = Path.home() / ".local" / "share" / "chat-local"
        self.attachments_dir = self.data_dir / "attachments"
        self.database = Database(self.data_dir / "chat-local.sqlite3")
        self.ollama = OllamaClient()
        self.chat_id = None
        self.worker_thread = None
        self.worker = None
        self.generating_chat_id = None
        self.fast_mode = False
        self.pending_images: list[str] = []
        self.icon_path = ""
        self.appearance_settings = self.database.get_appearance_settings()

        root = QWidget()
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)
        self.root_widget = root
        layout = QHBoxLayout(root)

        sidebar = QVBoxLayout()
        self.chat_search = QLineEdit()
        self.chat_search.setPlaceholderText("Buscar conversas...")
        self.chat_search.textChanged.connect(self.load_chats)
        self.chat_list = QListWidget()
        self.chat_list.setIconSize(QSize(32, 32))
        self.chat_list.itemClicked.connect(self.open_chat)
        new_chat_button = QPushButton("+ Novo chat")
        new_chat_button.setObjectName("newChatButton")
        new_chat_button.clicked.connect(self.open_new_chat_menu)
        rename_chat_button = QPushButton("Renomear chat")
        rename_chat_button.clicked.connect(self.rename_chat)
        delete_chat_button = QPushButton("Excluir chat")
        delete_chat_button.clicked.connect(self.delete_chat)
        export_button = QPushButton("Exportar conversa")
        export_button.clicked.connect(self.export_current_chat)
        copy_button = QPushButton("Copiar última resposta")
        copy_button.clicked.connect(self.copy_last_response)
        regenerate_button = QPushButton("Regenerar resposta")
        regenerate_button.clicked.connect(self.regenerate_response)
        sidebar.addWidget(self.chat_search)
        sidebar.addWidget(new_chat_button)
        sidebar.addWidget(self.chat_list)
        sidebar.addWidget(rename_chat_button)
        sidebar.addWidget(export_button)
        sidebar.addWidget(copy_button)
        sidebar.addWidget(regenerate_button)
        sidebar.addWidget(delete_chat_button)

        content = QVBoxLayout()
        model_layout = QHBoxLayout()
        model_layout.addWidget(QLabel("Modelo"))
        self.model_combo = QComboBox()
        model_layout.addWidget(self.model_combo, 1)
        save_button = QPushButton("Salvar persona")
        save_button.clicked.connect(self.save_persona)
        model_layout.addWidget(save_button)
        appearance_button = QPushButton("Aparência")
        appearance_button.clicked.connect(self.open_appearance_settings)
        model_layout.addWidget(appearance_button)

        persona = QFormLayout()
        self.title_edit = QLineEdit()
        self.system_edit = QTextEdit()
        self.system_edit.setMaximumHeight(110)
        icon_controls = QHBoxLayout()
        self.icon_preview = QLabel("Sem ícone")
        self.icon_preview.setFixedSize(56, 56)
        self.icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        choose_icon_button = QPushButton("Escolher imagem")
        choose_icon_button.clicked.connect(self.choose_icon)
        clear_icon_button = QPushButton("Remover")
        clear_icon_button.clicked.connect(lambda: self.set_icon_path(""))
        icon_controls.addWidget(self.icon_preview)
        icon_controls.addWidget(choose_icon_button)
        icon_controls.addWidget(clear_icon_button)
        icon_controls.addStretch()
        self.temperature_edit = QDoubleSpinBox()
        self.temperature_edit.setRange(0, 2)
        self.temperature_edit.setSingleStep(0.1)
        self.temperature_edit.setValue(0.7)
        persona.addRow("Nome", self.title_edit)
        persona.addRow("Ícone da IA", icon_controls)
        persona.addRow("Instrucoes", self.system_edit)
        persona.addRow("Temperatura", self.temperature_edit)

        self.messages_edit = QTextEdit()
        self.messages_edit.setReadOnly(True)
        self.messages_edit.setObjectName("messagesEdit")
        self.thinking_toggle = QPushButton("Pensamento do modelo")
        self.thinking_toggle.setCheckable(True)
        self.thinking_toggle.setEnabled(False)
        self.thinking_edit = QTextEdit()
        self.thinking_edit.setReadOnly(True)
        self.thinking_edit.setMaximumHeight(150)
        self.thinking_edit.hide()
        self.thinking_toggle.toggled.connect(self.thinking_edit.setVisible)
        self.input_edit = QTextEdit()
        self.input_edit.setObjectName("inputEdit")
        self.input_edit.setFixedHeight(90)
        attachment_row = QHBoxLayout()
        attach_button = QPushButton("Anexar imagens")
        attach_button.clicked.connect(self.choose_message_images)
        clear_attachments_button = QPushButton("Limpar anexos")
        clear_attachments_button.clicked.connect(self.clear_pending_images)
        self.attachment_label = QLabel("Nenhuma imagem anexada")
        attachment_row.addWidget(attach_button)
        attachment_row.addWidget(clear_attachments_button)
        attachment_row.addWidget(self.attachment_label, 1)
        self.send_button = QPushButton("Enviar")
        self.send_button.setObjectName("sendButton")
        self.send_button.clicked.connect(self.send_message)
        self.abort_button = QPushButton("Parar geração")
        self.abort_button.clicked.connect(self.abort_generation)
        self.abort_button.hide()
        self.status_label = QLabel("")

        content.addLayout(model_layout)
        content.addLayout(persona)
        content.addWidget(self.thinking_toggle)
        content.addWidget(self.thinking_edit)
        content.addWidget(self.messages_edit, 1)
        content.addLayout(attachment_row)
        content.addWidget(self.input_edit)
        send_controls = QHBoxLayout()
        send_controls.addWidget(self.send_button)
        send_controls.addWidget(self.abort_button)
        content.addLayout(send_controls)
        content.addWidget(self.status_label)

        layout.addLayout(sidebar, 1)
        layout.addLayout(content, 3)

        self.apply_appearance()
        self.load_models()
        self.load_chats()

    def open_appearance_settings(self):
        settings = self.appearance_settings
        dialog = QDialog(self)
        dialog.setWindowTitle("Aparência")
        form = QFormLayout(dialog)

        theme_combo = QComboBox()
        theme_combo.addItem("Seguir o sistema", "system")
        theme_combo.addItem("Claro", "light")
        theme_combo.addItem("Escuro", "dark")
        theme_index = theme_combo.findData(settings["theme"])
        if theme_index >= 0:
            theme_combo.setCurrentIndex(theme_index)
        form.addRow("Tema", theme_combo)

        accent_color = QColor(settings["accent_color"])
        if not accent_color.isValid():
            accent_color = QColor("#4f46e5")
        selected_accent = {"value": accent_color.name()}
        accent_button = QPushButton(selected_accent["value"])

        def update_accent_color():
            color = QColorDialog.getColor(
                QColor(selected_accent["value"]),
                dialog,
                "Escolher cor de destaque",
            )
            if color.isValid():
                selected_accent["value"] = color.name()
                accent_button.setText(color.name())

        accent_button.clicked.connect(update_accent_color)
        form.addRow("Cor de destaque", accent_button)

        font_size = QSpinBox()
        font_size.setRange(10, 24)
        font_size.setValue(int(settings["font_size"]))
        font_size.setSuffix(" pt")
        form.addRow("Texto das conversas", font_size)

        background_row = QHBoxLayout()
        background_edit = QLineEdit(settings["background_image"])
        background_edit.setReadOnly(True)
        background_edit.setPlaceholderText("Nenhuma imagem escolhida")
        choose_background_button = QPushButton("Escolher imagem")
        clear_background_button = QPushButton("Remover")

        def choose_background():
            path, _ = QFileDialog.getOpenFileName(
                dialog,
                "Escolher imagem de fundo",
                "",
                "Imagens (*.png *.jpg *.jpeg *.bmp *.webp)",
            )
            if path:
                background_edit.setText(path)

        choose_background_button.clicked.connect(choose_background)
        clear_background_button.clicked.connect(lambda: background_edit.clear())
        background_row.addWidget(background_edit, 1)
        background_row.addWidget(choose_background_button)
        background_row.addWidget(clear_background_button)
        form.addRow("Imagem de fundo do app", background_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        background_image = background_edit.text()
        if background_image and QPixmap(background_image).isNull():
            QMessageBox.warning(
                self,
                "Imagem inválida",
                "Não foi possível carregar essa imagem de fundo.",
            )
            return

        self.database.save_appearance_settings(
            theme_combo.currentData(),
            selected_accent["value"],
            font_size.value(),
            background_image,
        )
        self.appearance_settings = self.database.get_appearance_settings()
        self.apply_appearance()

    def apply_appearance(self):
        settings = self.appearance_settings
        accent = QColor(settings["accent_color"])
        if not accent.isValid():
            accent = QColor("#4f46e5")
        accent_color = accent.name()

        if settings["theme"] == "dark":
            background = "#1f2329"
            surface = "#292f38"
            text = "#f3f4f6"
            border = "#454d59"
            theme_styles = f"""
                QWidget {{ color: {text}; }}
                QMainWindow, QWidget#rootWidget {{ background-color: {background}; }}
                QLineEdit, QTextEdit, QComboBox, QDoubleSpinBox, QSpinBox, QListWidget {{
                    background-color: {surface};
                    color: {text};
                    border: 1px solid {border};
                    border-radius: 5px;
                    padding: 5px;
                }}
                QPushButton {{
                    color: {text};
                    background-color: {surface};
                    border: 1px solid {border};
                    border-radius: 5px;
                    padding: 6px 10px;
                }}
                QListWidget::item:selected {{
                    background-color: {accent_color};
                    color: white;
                }}
            """
        elif settings["theme"] == "light":
            background = "#f4f6f9"
            surface = "#ffffff"
            text = "#20242b"
            border = "#cbd2dc"
            theme_styles = f"""
                QWidget {{ color: {text}; }}
                QMainWindow, QWidget#rootWidget {{ background-color: {background}; }}
                QLineEdit, QTextEdit, QComboBox, QDoubleSpinBox, QSpinBox, QListWidget {{
                    background-color: {surface};
                    color: {text};
                    border: 1px solid {border};
                    border-radius: 5px;
                    padding: 5px;
                }}
                QPushButton {{
                    color: {text};
                    background-color: {surface};
                    border: 1px solid {border};
                    border-radius: 5px;
                    padding: 6px 10px;
                }}
                QListWidget::item:selected {{
                    background-color: {accent_color};
                    color: white;
                }}
            """
        else:
            theme_styles = ""

        accent_styles = f"""
            QPushButton#sendButton, QPushButton#newChatButton {{
                background-color: {accent_color};
                color: white;
                border: 1px solid {accent_color};
                border-radius: 5px;
                padding: 6px 10px;
            }}
            QPushButton#sendButton:hover, QPushButton#newChatButton:hover {{
                background-color: {accent_color};
                border-color: {accent_color};
            }}
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus,
            QDoubleSpinBox:focus, QSpinBox:focus {{
                border: 1px solid {accent_color};
            }}
        """

        background_image = settings["background_image"]
        if background_image and not QPixmap(background_image).isNull():
            image_url = QUrl.fromLocalFile(background_image).toString()
            theme_styles += f"""
                QWidget#rootWidget {{
                    border-image: url("{image_url}") 0 0 0 0 stretch stretch;
                }}
            """

        app = QApplication.instance()
        if app:
            app.setStyleSheet(theme_styles + accent_styles)

        font = self.messages_edit.font()
        font.setPointSize(int(settings["font_size"]))
        self.messages_edit.setFont(font)
        self.input_edit.setFont(font)

    def load_models(self):
        try:
            models = self.ollama.list_models()
            self.model_combo.clear()
            self.model_combo.addItems(models)
        except OllamaError as exc:
            QMessageBox.warning(self, "Ollama", str(exc))

    def load_chats(self):
        selected_chat_id = self.chat_id
        query = self.chat_search.text().strip().casefold()
        self.chat_list.clear()
        for chat in self.database.list_chats():
            if query and query not in chat["title"].casefold():
                contents = self.database.list_messages(chat["id"])
                if not any(query in message["content"].casefold() for message in contents):
                    continue
            item = QListWidgetItem(chat["title"])
            if chat["icon_path"]:
                icon = QIcon(chat["icon_path"])
                if not icon.isNull():
                    item.setIcon(icon)
            item.setData(256, chat["id"])
            self.chat_list.addItem(item)
            if chat["id"] == selected_chat_id:
                self.chat_list.setCurrentItem(item)
        if self.chat_list.count() and selected_chat_id is None:
            self.chat_list.setCurrentRow(0)
            self.open_chat(self.chat_list.currentItem())

    def open_new_chat_menu(self):
        menu = QMenu(self)
        menu.addAction("Chat em branco", lambda: self.create_chat())
        menu.addSeparator()
        templates = (
            (
                "Conversa rápida",
                "Você é uma companhia de conversa leve e natural. Responda com rapidez "
                "e poucas frases, sem repetir ideias nem fazer introduções longas. "
                "Faça uma pergunta simples quando quiser manter a conversa.",
                True,
            ),
            (
                "Programador",
                "Você é um assistente de programação. Explique soluções com clareza, "
                "sugira código legível e ajude a investigar erros.",
                False,
            ),
            (
                "Professor",
                "Você é um professor paciente. Explique conceitos passo a passo, "
                "use exemplos simples e adapte a explicação às dúvidas do estudante.",
                False,
            ),
            (
                "Escritor",
                "Você é um assistente de escrita. Ajude a organizar ideias, revisar "
                "textos e adaptar o tom ao objetivo informado pelo usuário.",
                False,
            ),
        )
        for title, system_prompt, fast_mode in templates:
            menu.addAction(
                title,
                lambda checked=False, name=title, prompt=system_prompt, fast=fast_mode: self.create_chat(
                    name, prompt, fast
                ),
            )
        button = self.sender()
        if isinstance(button, QPushButton):
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def create_chat(
        self,
        title: str = "Novo chat",
        system_prompt: str = "",
        fast_mode: bool = False,
    ):
        model = self.model_combo.currentText()
        if not model:
            QMessageBox.warning(self, "Modelo", "Nenhum modelo Ollama disponivel.")
            return
        self.chat_search.clear()
        chat_id = self.database.create_chat(
            title,
            model,
            system_prompt,
            fast_mode=fast_mode,
        )
        self.chat_id = chat_id
        self.load_chats()
        for row in range(self.chat_list.count()):
            item = self.chat_list.item(row)
            if item.data(256) == chat_id:
                self.chat_list.setCurrentItem(item)
                self.open_chat(item)
                break
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def rename_chat(self):
        if self.chat_id is None:
            return
        chat = self.database.get_chat(self.chat_id)
        if chat is None:
            return
        title, accepted = QInputDialog.getText(
            self,
            "Renomear conversa",
            "Nome da conversa:",
            text=chat["title"],
        )
        if not accepted:
            return
        title = title.strip()
        if not title:
            QMessageBox.information(self, "Nome inválido", "O nome não pode ficar vazio.")
            return
        self.database.update_chat(
            self.chat_id,
            title,
            chat["model"],
            chat["system_prompt"],
            chat["temperature"],
            chat["icon_path"],
            bool(chat["fast_mode"]),
        )
        self.title_edit.setText(title)
        self.load_chats()

    def open_chat(self, item):
        if item is None:
            return
        chat_id = item.data(256)
        chat = self.database.get_chat(chat_id)
        if chat is None:
            return
        self.chat_id = chat_id
        self.title_edit.setText(chat["title"])
        self.system_edit.setPlainText(chat["system_prompt"])
        self.temperature_edit.setValue(chat["temperature"])
        self.fast_mode = bool(chat["fast_mode"])
        self.set_icon_path(chat["icon_path"])
        self.clear_pending_images()
        model_index = self.model_combo.findText(chat["model"])
        if model_index >= 0:
            self.model_combo.setCurrentIndex(model_index)
        messages = self.database.list_messages(chat_id)
        self.messages_edit.clear()
        latest_thinking = ""
        for message in messages:
            self.append_message(
                message["role"],
                message["content"],
                json.loads(message["image_paths"]),
                bool(message["interrupted"]),
            )
            if message["role"] == "assistant" and message["thinking"]:
                latest_thinking = message["thinking"]
        self.show_saved_thinking(latest_thinking)

    def show_saved_thinking(self, thinking: str):
        self.thinking_edit.setPlainText(thinking)
        self.thinking_toggle.setChecked(False)
        self.thinking_toggle.setEnabled(bool(thinking))
        self.thinking_toggle.setText(
            "Ver pensamento do modelo" if thinking else "Pensamento não disponível"
        )

    def save_persona(self):
        if self.chat_id is None:
            return
        title = self.title_edit.text().strip() or "Novo chat"
        self.database.update_chat(
            self.chat_id,
            title,
            self.model_combo.currentText(),
            self.system_edit.toPlainText().strip(),
            self.temperature_edit.value(),
            self.icon_path,
            self.fast_mode,
        )
        self.load_chats()

    def choose_icon(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Escolher ícone da IA",
            "",
            "Imagens (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if path:
            self.set_icon_path(path)

    def set_icon_path(self, path: str):
        self.icon_path = path
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            self.icon_preview.clear()
            self.icon_preview.setText("Sem ícone")
            return
        self.icon_preview.setPixmap(
            pixmap.scaled(
                self.icon_preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def choose_message_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Anexar imagens à mensagem",
            "",
            "Imagens (*.png *.jpg *.jpeg)",
        )
        if not paths:
            return

        self.attachments_dir.mkdir(parents=True, exist_ok=True)
        for path in paths:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                QMessageBox.warning(
                    self,
                    "Imagem inválida",
                    f"Não foi possível abrir a imagem: {Path(path).name}",
                )
                continue
            destination = self.attachments_dir / f"{uuid4().hex}_{Path(path).name}"
            try:
                shutil.copyfile(path, destination)
            except OSError as exc:
                QMessageBox.warning(
                    self,
                    "Falha ao anexar imagem",
                    f"Não foi possível copiar {Path(path).name}: {exc}",
                )
                continue
            self.pending_images.append(str(destination))
        self.update_attachment_label()

    def update_attachment_label(self):
        names = [attachment_display_name(path) for path in self.pending_images]
        self.attachment_label.setText(", ".join(names) if names else "Nenhuma imagem anexada")

    def clear_pending_images(self):
        self.pending_images.clear()
        if hasattr(self, "attachment_label"):
            self.update_attachment_label()

    def export_current_chat(self):
        if self.chat_id is None:
            QMessageBox.information(self, "Exportar conversa", "Selecione uma conversa.")
            return
        chat = self.database.get_chat(self.chat_id)
        if chat is None:
            return
        safe_title = "".join(
            character if character not in "/\\\0" else "-"
            for character in chat["title"]
        )
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Exportar conversa",
            f"{safe_title}.md",
            "Markdown (*.md);;Texto simples (*.txt)",
        )
        if not path:
            return
        markdown = selected_filter.startswith("Markdown")
        suffix = ".md" if markdown else ".txt"
        if Path(path).suffix.lower() not in {".md", ".txt"}:
            path += suffix
        content = format_chat_export(
            chat["title"],
            [dict(message) for message in self.database.list_messages(self.chat_id)],
            markdown,
        )
        try:
            Path(path).write_text(content, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Falha ao exportar", str(exc))
            return
        self.status_label.setText(f"Conversa exportada: {path}")

    def copy_last_response(self):
        if self.chat_id is None:
            return
        messages = self.database.list_messages(self.chat_id)
        answer = next(
            (message["content"] for message in reversed(messages) if message["role"] == "assistant"),
            None,
        )
        if answer is None:
            QMessageBox.information(self, "Copiar resposta", "Ainda não há resposta para copiar.")
            return
        QApplication.clipboard().setText(answer)
        self.status_label.setText("Última resposta copiada.")

    def regenerate_response(self):
        if self.chat_id is None or self.worker_thread is not None:
            return
        messages = self.database.list_messages(self.chat_id)
        if messages and messages[-1]["role"] == "assistant":
            self.database.delete_last_assistant_message(self.chat_id)
            self.messages_edit.clear()
            messages = self.database.list_messages(self.chat_id)
            latest_thinking = ""
            for message in messages:
                self.append_message(
                    message["role"],
                    message["content"],
                    json.loads(message["image_paths"]),
                    bool(message["interrupted"]),
                )
                if message["role"] == "assistant" and message["thinking"]:
                    latest_thinking = message["thinking"]
            self.show_saved_thinking(latest_thinking)
        if not messages or messages[-1]["role"] != "user":
            QMessageBox.information(
                self,
                "Regenerar resposta",
                "Não há uma mensagem recente do usuário para responder novamente.",
            )
            return
        self.request_response()

    def delete_chat(self):
        if self.chat_id is None:
            return
        answer = QMessageBox.question(
            self,
            "Excluir chat",
            "Deseja excluir este chat e suas mensagens?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.database.delete_chat(self.chat_id)
        self.chat_id = None
        self.clear_pending_images()
        self.messages_edit.clear()
        self.title_edit.clear()
        self.system_edit.clear()
        self.show_saved_thinking("")
        self.set_icon_path("")
        self.load_chats()

    def append_message(
        self,
        role: str,
        content: str,
        image_paths: list[str] | None = None,
        interrupted: bool = False,
    ):
        label = "Você" if role == "user" else "IA"
        if role == "assistant" and interrupted:
            label = "IA (geração interrompida)"
        self.messages_edit.append(f"<b>{label}:</b>")
        self.messages_edit.append(html.escape(content).replace("\n", "<br>"))
        for path in image_paths or []:
            self.messages_edit.append(
                f"<i>[Imagem anexada: {html.escape(attachment_display_name(path))}]</i>"
            )
        self.messages_edit.append("")

    def send_message(self):
        if self.chat_id is None:
            QMessageBox.information(self, "Chat", "Crie um chat antes de enviar uma mensagem.")
            return
        if self.worker_thread is not None:
            return

        content = self.input_edit.toPlainText().strip()
        model = self.model_combo.currentText()
        if (not content and not self.pending_images) or not model:
            return

        image_paths = self.pending_images.copy()
        self.database.add_message(self.chat_id, "user", content, image_paths)
        self.append_message("user", content, image_paths)
        self.input_edit.clear()
        self.clear_pending_images()
        self.request_response()

    def request_response(self):
        if self.chat_id is None or self.worker_thread is not None:
            return
        chat_id = self.chat_id
        model = self.model_combo.currentText()
        if not model:
            return
        messages = []
        persona_prompt = self.system_edit.toPlainText().strip()
        system_prompt = DEFAULT_RESPONSE_INSTRUCTION
        if persona_prompt:
            system_prompt += f"\n\nInstruções da persona:\n{persona_prompt}"
        messages.append({"role": "system", "content": system_prompt})
        try:
            for message in self.database.list_messages(chat_id):
                request_message = {
                    "role": message["role"],
                    "content": message["content"],
                }
                image_paths = json.loads(message["image_paths"])
                if image_paths:
                    request_message["images"] = [
                        base64.b64encode(Path(path).read_bytes()).decode("ascii")
                        for path in image_paths
                    ]
                messages.append(request_message)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Falha ao carregar imagem",
                f"Não foi possível preparar uma imagem do histórico: {exc}",
            )
            return

        self.worker_thread = QThread()
        self.worker = ChatWorker(
            self.ollama,
            model,
            messages,
            self.temperature_edit.value(),
            self.fast_mode,
        )
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.chunk_received.connect(self.receive_chunk)
        self.worker.thinking_received.connect(self.receive_thinking)
        self.worker.finished.connect(self.finish_response)
        self.worker.cancelled.connect(self.finish_cancelled)
        self.worker.failed.connect(self.fail_response)
        self.messages_edit.append("<b>IA:</b>")
        self.thinking_edit.clear()
        self.thinking_toggle.setChecked(False)
        self.thinking_toggle.setEnabled(True)
        self.thinking_toggle.setText("Aguardando pensamento do modelo...")
        self.status_label.setText("Aguardando resposta do modelo...")
        self.send_button.setEnabled(False)
        self.abort_button.setEnabled(True)
        self.abort_button.show()
        self.generating_chat_id = chat_id
        self.worker_thread.start()

    def abort_generation(self):
        if self.worker is None:
            return
        self.abort_button.setEnabled(False)
        self.status_label.setText("Interrompendo a geração...")
        self.worker.cancel()

    def receive_chunk(self, chunk: str):
        if self.generating_chat_id != self.chat_id:
            return
        cursor = self.messages_edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.messages_edit.setTextCursor(cursor)
        self.messages_edit.ensureCursorVisible()

    def receive_thinking(self, chunk: str):
        if self.generating_chat_id != self.chat_id:
            return
        if not self.thinking_toggle.isChecked():
            self.thinking_toggle.setChecked(True)
        self.thinking_toggle.setText("Pensamento do modelo (em tempo real)")
        cursor = self.thinking_edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.thinking_edit.setTextCursor(cursor)
        self.thinking_edit.ensureCursorVisible()

    def finish_response(self, answer: str, thinking: str):
        chat_id = self.generating_chat_id
        if answer or thinking:
            if chat_id is not None:
                self.database.add_message(
                    chat_id,
                    "assistant",
                    answer,
                    thinking=thinking,
                )
            if chat_id == self.chat_id:
                if answer:
                    self.messages_edit.append("")
                self.thinking_toggle.setText(
                    "Ver pensamento do modelo"
                    if thinking
                    else "Este modelo não forneceu pensamento"
                )
                self.thinking_toggle.setEnabled(bool(thinking))
            self.status_label.setText("")
        if not answer:
            self.status_label.setText("O modelo terminou sem retornar texto.")
            if thinking:
                details = (
                    "O modelo mostrou o pensamento, mas não produziu a resposta final. "
                    "A mensagem foi mantida; selecione qwen3-vl:4b e clique em "
                    "Regenerar resposta para tentar novamente."
                )
            else:
                details = "O modelo nao retornou texto."
            QMessageBox.warning(self, "Resposta vazia", details)
        self.cleanup_worker()

    def finish_cancelled(self, answer: str, thinking: str, reason: str):
        chat_id = self.generating_chat_id
        if chat_id is not None and (answer or thinking):
            self.database.add_message(
                chat_id,
                "assistant",
                answer,
                thinking=thinking,
                interrupted=True,
            )
        if chat_id == self.chat_id:
            cursor = self.messages_edit.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            if reason == "repetition":
                cursor.insertText("\n[interrompida: pensamento repetitivo detectado]")
            else:
                cursor.insertText("\n[geração interrompida]")
            self.messages_edit.setTextCursor(cursor)
            self.thinking_toggle.setText(
                "Pensamento repetitivo detectado"
                if reason == "repetition"
                else "Pensamento parcial (geração interrompida)"
                if thinking
                else "Pensamento não disponível"
            )
            self.thinking_toggle.setEnabled(bool(thinking))
        if reason == "repetition":
            self.status_label.setText(
                "Parei a geração porque o pensamento entrou em repetição."
            )
        else:
            self.status_label.setText("Geração interrompida.")
        self.cleanup_worker()

    def fail_response(self, message: str):
        if self.generating_chat_id == self.chat_id:
            has_partial_thinking = bool(self.thinking_edit.toPlainText())
            self.thinking_toggle.setText(
                "Pensamento parcial (geração interrompida)"
                if has_partial_thinking
                else "Pensamento não disponível"
            )
            self.thinking_toggle.setEnabled(has_partial_thinking)
        self.status_label.setText("Falha ao gerar resposta.")
        QMessageBox.warning(self, "Erro", message)
        self.cleanup_worker()

    def cleanup_worker(self):
        if self.worker_thread is not None:
            self.worker_thread.quit()
            self.worker_thread.wait()
        self.worker_thread = None
        self.worker = None
        self.generating_chat_id = None
        self.send_button.setEnabled(True)
        self.abort_button.setEnabled(False)
        self.abort_button.hide()

    def closeEvent(self, event):
        self.cleanup_worker()
        self.database.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
