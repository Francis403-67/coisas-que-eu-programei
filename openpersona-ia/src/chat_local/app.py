import base64
import argparse
import html
import json
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from difflib import SequenceMatcher
from threading import Event
from time import monotonic
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QIODevice, QLocale, QObject, QSaveFile, QSignalBlocker, QSize, QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QMovie,
    QImage,
    QImageReader,
    QPalette,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextDocumentFragment,
    QTextFormat,
)
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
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
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from chat_local.i18n import LANGUAGES, configure_language, save_language, saved_language, tr
from chat_local.activities import ModelActivity, PromptLibrary
from chat_local.adaptive import resolve_limits
from chat_local.adaptive_dialog import AdaptiveDialog, AdaptiveProbe
from chat_local.appearance import (
    DENSITIES, THEMES, AppearanceDialog, AppearanceRoot, ThemedDialog, window_styles,
)
from chat_local.attachments import AttachmentPreview, MessageComposer, remove_unreferenced_images
from chat_local.guardian import (
    FALLBACK, LOCAL_NOTICE, MAX_REPLY_CHARS, NOTICE, GuardianTurn, candidate_events,
    local_deescalation, violates_policy,
)
from chat_local.history_dialogs import confirm_context_reset, confirm_message_deletion
from chat_local.database import Database
from chat_local.backup import create_backup, import_backup
from chat_local.export import attachment_display_name, format_chat_export
from chat_local.mascot import MascotController, mascot_splash
from chat_local.model_manager import ModelManagerDialog
from chat_local.ollama import OllamaClient, OllamaError
from chat_local.personas import PersonaLibrary
from chat_local.customization import dashboard_preferences, edit_dashboard, edit_persona, local_extensions
from chat_local.platform_support import (
    data_directory, get_desktop_directory, is_windows, speech_engine_order, supports_desktop_tools,
    windows_app_icon, write_chat_shortcut,
)


DEFAULT_RESPONSE_INSTRUCTION = (
    "Responda de forma direta, clara e concisa. Use apenas os detalhes necessários "
    "para resolver o pedido. Não repita a pergunta nem ideias que já explicou; "
    "evite rodeios, introduções desnecessárias, frases de preenchimento e comentários "
    "sobre o próprio processo. Se precisar de informação, faça uma pergunta objetiva. "
    "Quando já tiver respondido, encerre."
)

FOLLOW_UPS = {
    "summarize": ("Resumir", "Resuma sua última resposta em até três pontos."),
    "clarify": ("Explicar melhor", "Explique sua última resposta com palavras mais simples."),
    "example": ("Dar exemplo", "Dê um exemplo prático do que você explicou na última resposta."),
}

MARKDOWN_FEATURES = (
    QTextDocument.MarkdownFeature.MarkdownDialectGitHub
    | QTextDocument.MarkdownFeature.MarkdownNoHTML
)

THINKING_CHECK_INTERVAL = 96
MAX_THINKING_CHARS = 6000
MAX_THINKING_SECONDS = 45


def _has_repeated_thinking_loop(text: str) -> bool:
    normalized_text = text.casefold()
    sentences = [
        words for sentence in re.split(r"[.!?;\n]+", normalized_text)
        if 4 <= len(words := re.findall(r"\w+", sentence)) <= 40
    ][-12:]
    for index, sentence in enumerate(sentences[2:], start=2):
        repetitions = sum(
            SequenceMatcher(None, earlier, sentence, autojunk=False).ratio() >= 0.82
            for earlier in sentences[:index]
        )
        if repetitions >= 2:
            return True

    words = re.findall(r"\w+", normalized_text)[-240:]
    for phrase_length in range(3, min(32, len(words) // 3) + 1):
        repetitions = 4 if phrase_length < 6 else 3
        span = phrase_length * repetitions
        for start in range(len(words) - span + 1):
            phrase = words[start : start + phrase_length]
            if all(
                phrase == words[offset : offset + phrase_length]
                for offset in range(start + phrase_length, start + span, phrase_length)
            ):
                return True
    return False


class ChatWorker(QObject):
    guardian_result = Signal(str)
    guardian_blocked = Signal()
    generation_metrics = Signal(str, float, float, object)
    retrying_without_thinking = Signal(str)
    finished = Signal(str, str)
    cancelled = Signal(str, str, str)
    failed = Signal(str, str, str)

    def __init__(
        self,
        client: OllamaClient,
        model: str,
        messages: list[dict],
        temperature: float,
        fast_mode: bool = False,
        block_repetitive_thinking: bool = True,
        *,
        token_limits: dict[str, int] | None = None,
        previous_answer: str = "",
    ):
        super().__init__()
        self.client = client
        self.model = model
        self.guardian = GuardianTurn(messages, self.guardian_result.emit)
        self.previous_answer = previous_answer
        self.temperature = temperature
        self.fast_mode = fast_mode
        self.block_repetitive_thinking = block_repetitive_thinking
        self.token_limits = token_limits or {}
        self._cancel_event = Event()
        self._cancel_reason = ""

    def cancel(self, reason: str = "user"):
        if not self._cancel_event.is_set():
            self._cancel_reason = reason
        self._cancel_event.set()
        self.client.cancel_current_request()

    def stream_attempt(
        self, think: bool | None, answer: list[str], thinking: list[str],
    ) -> str | None:
        if self._cancel_event.is_set():
            return None
        thinking_started_at = None
        thinking_length = 0
        reply_length = 0
        last_thinking_check = 0
        has_answer = False
        started = monotonic()
        first_text = None
        options = dict(self.token_limits)
        if getattr(self.client, "supports_stream_metrics", False):
            options["report_metrics"] = True
        events = candidate_events(
            self.client, self.model, self.guardian.request_messages(), self.temperature, self._cancel_event, think=think, **options,
        )
        with closing(events):
            for event_type, chunk in events:
                if self._cancel_event.is_set():
                    return None
                if event_type == "metrics":
                    metrics = json.loads(chunk)
                    tokens, duration = metrics["tokens"], metrics["duration"]
                    if first_text is not None:
                        rate = tokens * 1e9 / duration if (
                            isinstance(tokens, int) and isinstance(duration, int) and duration > 0
                        ) else -1
                        self.generation_metrics.emit(self.model, first_text, rate, metrics)
                    continue
                reply_length += len(chunk)
                if reply_length > MAX_REPLY_CHARS:
                    return "guardian_limit"
                if event_type == "content":
                    if first_text is None and chunk.strip():
                        first_text = monotonic() - started
                        self.generation_metrics.emit(self.model, first_text, -1, None)
                    answer.append(chunk)
                    has_answer = has_answer or bool(chunk.strip())
                    continue

                thinking.append(chunk)
                if not self.block_repetitive_thinking or has_answer:
                    continue

                if thinking_started_at is None:
                    thinking_started_at = monotonic()
                thinking_length += len(chunk)
                if (
                    thinking_length >= MAX_THINKING_CHARS
                    or monotonic() - thinking_started_at >= MAX_THINKING_SECONDS
                ):
                    return "thinking_limit"
                if thinking_length - last_thinking_check >= THINKING_CHECK_INTERVAL:
                    last_thinking_check = thinking_length
                    if _has_repeated_thinking_loop("".join(thinking)):
                        return "repetition"

        if self.block_repetitive_thinking and thinking and not has_answer:
            return "no_answer"
        return None

    def run(self):
        local_reply = local_deescalation(self.guardian.messages)
        if local_reply and not self._cancel_event.is_set():
            self.guardian_result.emit("local")
            self.finished.emit(local_reply, "")
            return
        answer = []
        thinking = []
        first_thinking = ""
        error = ""
        reason = None
        try:
            reason = self.stream_attempt(False if self.fast_mode else None, answer, thinking)
            if reason and reason != "guardian_limit" and not self.fast_mode and not self._cancel_event.is_set():
                first_thinking = "".join(thinking)
                answer.clear()
                thinking.clear()
                self.retrying_without_thinking.emit(reason)
                reason = self.stream_attempt(False, answer, thinking)
                if not reason and not "".join(answer).strip():
                    reason = "no_answer"
        except OllamaError as exc:
            error = str(exc) or "O Ollama não conseguiu gerar a resposta."
        except Exception as exc:
            error = f"Falha inesperada ao gerar resposta ({type(exc).__name__}): {exc}"

        final_answer = "".join(answer)
        final_thinking = "".join(thinking)
        candidate = self.previous_answer + " " + final_answer if self.previous_answer else final_answer
        trace = final_thinking or first_thinking
        unsuitable = reason == "guardian_limit" or self.guardian.unsafe(candidate) or self.guardian.unsafe(trace)
        if self._cancel_event.is_set():
            if unsuitable:
                self.guardian_result.emit("blocked")
            self.cancelled.emit(
                "" if unsuitable else final_answer, "" if unsuitable else trace,
                self._cancel_reason or "user",
            )
        elif unsuitable:
            self.guardian.corrective = True
            self.recover()
        elif error:
            self.failed.emit(tr("Falha ao gerar resposta.") if violates_policy(error) else error, final_answer, trace)
        elif reason:
            self.cancelled.emit(final_answer, trace, reason)
        else:
            self.finished.emit(final_answer, final_thinking)

    def recover(self):
        answer, thinking = [], []
        try:
            reason = self.stream_attempt(False, answer, thinking)
        except Exception:
            reason = "failed"
        if self._cancel_event.is_set():
            self.guardian_result.emit("blocked")
            self.cancelled.emit("", "", self._cancel_reason or "user")
            return
        text, trace = "".join(answer), "".join(thinking)
        candidate = self.previous_answer + " " + text if self.previous_answer else text
        if reason or not text.strip() or self.guardian.unsafe(trace):
            self.guardian_result.emit("blocked")
        elif self.guardian.review(candidate) == "allowed":
            self.finished.emit(text, trace)
            return
        self.guardian_blocked.emit()


class ConversationView(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.link_color = self.palette().color(QPalette.ColorRole.Text)

    def loadResource(self, resource_type, url):
        # Model output is displayed without loading linked files or images.
        return None

    def set_link_color(self, color: QColor):
        if self.link_color != color:
            self.link_color = color
            self.color_links()

    def color_links(self, start: int = 0):
        document = self.document()
        block = document.findBlock(start)
        anchors = []
        while block.isValid():
            fragment_iterator = block.begin()
            while not fragment_iterator.atEnd():
                fragment = fragment_iterator.fragment()
                char_format = fragment.charFormat()
                if char_format.isAnchor() and char_format.foreground().color() != self.link_color:
                    anchors.append((fragment.position(), fragment.length()))
                fragment_iterator += 1
            block = block.next()
        formatting = QTextCharFormat()
        formatting.setForeground(self.link_color)
        cursor = QTextCursor(document)
        for position, length in anchors:
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(formatting)


class MainWindow(QMainWindow):
    guardian_event = Signal(str)

    def __init__(self, initial_chat_id: int | None = None, *, show_startup=False):
        super().__init__()
        self.setWindowTitle("OPENpersona.ia")
        self.setObjectName("chatWindow")
        self.resize(1000, 700)

        self.data_dir = data_directory()
        self.attachments_dir = self.data_dir / "attachments"
        self.database = Database(self.data_dir / "chat-local.sqlite3")
        self.mascot = MascotController(self)
        self.startup_splash = None
        if show_startup and self.mascot.settings.visible:
            self.startup_splash = mascot_splash()
            QApplication.processEvents()
        self.ollama = OllamaClient()
        self.ollama.guardian_report = self.guardian_event.emit
        self.guardian_event.connect(self.record_guardian_event)
        self.guardian_notice = ""
        self.adaptive_probe = AdaptiveProbe(self)
        self.installed_models: list[str] = []
        self.ollama_unreachable = False
        self.chat_id = None
        self.mobile = None
        self.remote_generation = False
        self.worker_thread = None
        self.worker = None
        self.chess_dialog = None
        self.pending_generation_metrics = None
        self.windows_vram = None
        self.generating_chat_id = None
        self.generation_revision = None
        self.pending_context_reset = None
        self.close_after_context_reset = False
        self.continuing_message_id = None
        self.regenerating_message_id = None
        self.message_action_token = uuid4().hex
        self.fast_mode = False
        self.block_repetitive_thinking = True
        self.is_favorite = False
        self.persona_voice_id = ""
        self.persona_voice_language = ""
        self.initial_chat_id = initial_chat_id
        self.pending_images: list[str] = []
        self.owned_pending_images: set[str] = set()
        self.icon_path = ""
        self.avatar_movie = None
        self.appearance_settings = self.database.get_appearance_settings()
        self.voice_settings = self.database.get_voice_settings()
        self.simple_mode = self.database.get_simple_mode()

        root = AppearanceRoot()
        self.setCentralWidget(root)
        self.root_widget = root
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setDocumentMode(True)
        root_layout.addWidget(self.tabs)
        self.chat_tab = QWidget()
        self.tabs.addTab(self.chat_tab, tr("Chat"))
        layout = QHBoxLayout(self.chat_tab)
        self.columns = layout

        sidebar_panel = QWidget()
        sidebar_panel.setObjectName("chatSidebar")
        sidebar = QVBoxLayout(sidebar_panel)
        sidebar.setContentsMargins(0, 0, 0, 0)
        self.chat_search = QLineEdit()
        self.chat_search.setPlaceholderText(tr("Buscar conversas..."))
        self.chat_search.textChanged.connect(self.load_chats)
        self.chat_list = QListWidget()
        self.chat_list.setIconSize(QSize(32, 32))
        self.chat_list.itemClicked.connect(self.open_chat)
        self.favorite_chat_button = QPushButton(tr("☆ Favoritar conversa"))
        self.favorite_chat_button.setCheckable(True)
        self.favorite_chat_button.clicked.connect(self.toggle_chat_favorite)
        self.new_chat_button = QPushButton(tr("+ Novo chat"))
        self.new_chat_button.setObjectName("newChatButton")
        self.new_chat_button.clicked.connect(self.open_new_chat_menu)
        conversation_button = QPushButton(tr("Conversa"))
        conversation_menu = QMenu(conversation_button)
        conversation_menu.addAction(tr("Renomear chat"), self.rename_chat)
        conversation_menu.addAction(tr("Criar atalho na Área de Trabalho"), self.create_desktop_shortcut)
        conversation_menu.addAction(tr("Exportar conversa"), self.export_current_chat)
        conversation_menu.addAction(tr("Reiniciar comportamento"), self.reset_persona_context)
        self.hide_chat_action = None
        if supports_desktop_tools():
            conversation_menu.addSeparator()
            self.hide_chat_action = conversation_menu.addAction(tr("Ocultar conversa"), self.hide_current_chat)
            conversation_menu.addAction(tr("Conversas ocultas"), self.open_hidden_chats)
        conversation_menu.addSeparator()
        self.pins_menu = conversation_menu.addMenu(tr("Respostas fixadas"))
        self.pins_menu.aboutToShow.connect(self.populate_pins)
        conversation_menu.addAction(tr("Copiar última resposta"), self.copy_last_response)
        conversation_menu.addAction(tr("Ouvir última resposta"), self.speak_last_response)
        conversation_menu.addAction(tr("Regenerar resposta"), self.regenerate_response)
        conversation_menu.addSeparator()
        conversation_menu.addAction(tr("Excluir chat"), self.delete_chat)
        conversation_button.setMenu(conversation_menu)

        self.stop_speech_button = QPushButton(tr("Parar áudio"))
        self.stop_speech_button.clicked.connect(self.stop_speech)
        self.stop_speech_button.setEnabled(False)
        sidebar.addWidget(self.chat_search)
        self.tag_filter = QComboBox()
        self.tag_filter.setAccessibleName(tr("Filtrar por etiqueta"))
        self.tag_filter.currentIndexChanged.connect(self.load_chats)
        sidebar.addWidget(self.tag_filter)
        sidebar.addWidget(self.new_chat_button)
        sidebar.addWidget(self.favorite_chat_button)
        sidebar.addWidget(self.chat_list)
        sidebar.addWidget(conversation_button)
        sidebar.addWidget(self.stop_speech_button)
        self.continue_button = QPushButton(tr("Continuar resposta"))
        self.continue_button.clicked.connect(self.continue_response)
        self.continue_button.setEnabled(False)
        self.continue_button.hide()
        self.simple_mode_hidden_widgets = [
            self.chat_search,
            self.favorite_chat_button,
            conversation_button,
        ]

        content = QVBoxLayout()
        model_layout = QHBoxLayout()
        model_layout.addWidget(QLabel(tr("Modelo")))
        self.model_combo = QComboBox()
        model_layout.addWidget(self.model_combo, 1)
        manage_models_button = QPushButton(tr("Gerenciar modelos"))
        manage_models_button.clicked.connect(lambda: self.open_model_manager())
        model_layout.addWidget(manage_models_button)
        self.persona_toggle = QPushButton(tr("Persona"))
        self.persona_toggle.setCheckable(True)
        model_layout.addWidget(self.persona_toggle)
        self.chat_avatar = QLabel()
        self.chat_avatar.setFixedSize(32, 32)
        self.chat_avatar.hide()
        model_layout.addWidget(self.chat_avatar)
        tools_button = QPushButton(tr("Ferramentas"))
        tools_menu = QMenu(tools_button)
        tools_menu.addAction(tr("Comparar modelos"), lambda: self.open_model_activity(False))
        tools_menu.addAction(tr("Modo de estudo"), lambda: self.open_model_activity(True))
        tools_menu.addAction(tr("Biblioteca de prompts"), self.open_prompt_library)
        tools_menu.addAction(tr("Projetos"), self.open_projects)
        tools_menu.addAction(tr("Perfil do modelo"), self.edit_model_profile)
        tools_menu.addAction(tr("Resumir conversa"), self.summarize_conversation)
        tools_menu.addAction(tr("Memória da persona"), self.edit_persona_memory)
        tools_menu.addAction(tr("Etiquetas da conversa"), self.edit_tags)
        tools_menu.addSeparator()
        tools_menu.addAction(tr("Salvar persona"), self.save_persona)
        tools_menu.addAction(tr("Aparência"), self.open_appearance_settings)
        tools_menu.addAction(tr("Idioma da interface"), self.choose_interface_language)
        tools_menu.addAction(tr("Configurar voz"), self.open_voice_settings)
        tools_menu.addAction(tr("Modo leve…"), self.open_light_mode_settings)
        tools_menu.addAction("OpenPersona Guardian", self.open_guardian)
        tools_menu.addAction("OpenPersona Mobile", self.open_mobile)
        tools_menu.addAction(tr("Sobre o OPENpersona.ia"), lambda: self.mascot.feature("about"))
        if sys.platform.startswith("linux"):
            tools_menu.addAction(tr("Monitor de GPU"), self.open_gpu_monitor)
        if supports_desktop_tools():
            tools_menu.addAction("OpenPersona Adaptive", self.open_adaptive)
            performance = tools_menu.addMenu(tr("Desempenho"))
            performance.addAction(tr("Liberar memória"), lambda: self.open_local_tool("MemoryDialog"))
            performance.addAction(tr("Histórico de desempenho"), lambda: self.open_local_tool("PerformanceDialog"))
            workspace = tools_menu.addMenu(tr("Pesquisa e escrita"))
            for label, dialog in (
                ("Rascunho e revisão", "DraftReviewDialog"), ("Modo aula", "LessonDialog"),
                ("Caderno de pesquisa", "NotebookDialog"), ("Comparador de prompts", "PromptComparisonDialog"),
                ("Leitura de PDFs locais", "PdfQuestionDialog"),
            ):
                workspace.addAction(tr(label), lambda checked=False, dialog=dialog: self.open_local_tool(dialog))
            tools_menu.addAction(tr("Atualizações"), self.open_updates)
        tools_menu.addSeparator()
        tools_menu.addAction(tr("Exportar backup completo"), self.export_full_backup)
        tools_menu.addAction(tr("Importar backup"), self.import_full_backup)
        tools_button.setMenu(tools_menu)
        model_layout.addWidget(tools_button)
        self.simple_mode_button = QPushButton(tr("Modo simples"))
        self.simple_mode_button.setCheckable(True)
        self.simple_mode_button.toggled.connect(self.set_simple_mode)
        model_layout.addWidget(self.simple_mode_button)
        self.simple_mode_hidden_widgets.append(self.persona_toggle)

        self.persona_panel = QWidget()
        self.persona_toggle.toggled.connect(self.persona_panel.setVisible)
        persona = QFormLayout(self.persona_panel)
        self.title_edit = QLineEdit()
        self.system_edit = QTextEdit()
        self.system_edit.setFixedHeight(64)
        icon_controls = QHBoxLayout()
        self.icon_preview = QLabel(tr("Sem ícone"))
        self.icon_preview.setFixedSize(56, 56)
        self.icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        choose_icon_button = QPushButton(tr("Escolher imagem"))
        choose_icon_button.clicked.connect(self.choose_icon)
        clear_icon_button = QPushButton(tr("Remover"))
        clear_icon_button.clicked.connect(lambda: self.change_chat_icon(""))
        icon_controls.addWidget(self.icon_preview)
        icon_controls.addWidget(choose_icon_button)
        icon_controls.addWidget(clear_icon_button)
        icon_controls.addStretch()
        self.temperature_edit = QDoubleSpinBox()
        self.temperature_edit.setRange(0, 2)
        self.temperature_edit.setSingleStep(0.1)
        self.temperature_edit.setValue(0.7)
        persona.addRow(tr("Nome"), self.title_edit)
        persona.addRow(tr("Ícone da IA"), icon_controls)
        self.animate_avatar = QCheckBox(tr("Animar avatar"))
        self.animate_avatar.toggled.connect(lambda: self.set_icon_path(self.icon_path))
        persona.addRow(self.animate_avatar)
        persona.addRow(tr("Instrucoes"), self.system_edit)
        advanced = QPushButton(tr("Editor avançado de persona"))
        advanced.clicked.connect(self.edit_persona_prompt)
        persona.addRow(advanced)
        persona.addRow(tr("Temperatura"), self.temperature_edit)
        self.fast_mode_checkbox = QCheckBox(tr("Resposta direta"))
        self.fast_mode_checkbox.setToolTip(tr("Pede ao Ollama para responder sem pensamento estendido."))
        self.fast_mode_checkbox.toggled.connect(self.set_fast_mode)
        self.block_repetitive_thinking_checkbox = QCheckBox(
            tr("Recuperar travamentos")
        )
        self.block_repetitive_thinking_checkbox.setToolTip(
            tr("Tenta novamente em modo direto se o pensamento se repetir, ultrapassar o limite "
            "ou terminar sem resposta.")
        )
        self.block_repetitive_thinking_checkbox.setChecked(True)
        self.block_repetitive_thinking_checkbox.toggled.connect(
            self.set_repetitive_thinking_block
        )
        generation_options = QHBoxLayout()
        generation_options.addWidget(self.fast_mode_checkbox)
        generation_options.addWidget(self.block_repetitive_thinking_checkbox)
        generation_options.addStretch()
        persona.addRow(tr("Geração"), generation_options)
        self.persona_voice_button = QPushButton(tr("Voz da persona: padrão"))
        self.persona_voice_button.clicked.connect(self.open_persona_voice_settings)
        persona.addRow(tr("Voz da persona"), self.persona_voice_button)

        self.messages_edit = ConversationView()
        self.messages_edit.setReadOnly(True)
        self.messages_edit.setMinimumHeight(62)
        self.messages_edit.setOpenLinks(False)
        self.messages_edit.anchorClicked.connect(self.handle_message_action)
        self.messages_edit.setObjectName("messagesEdit")
        self.message_search_panel = QWidget()
        message_search_row = QHBoxLayout(self.message_search_panel)
        message_search_row.setContentsMargins(0, 0, 0, 0)
        self.message_search_edit = QLineEdit()
        self.message_search_edit.setPlaceholderText(tr("Buscar nesta conversa..."))
        self.message_search_edit.textChanged.connect(self.reset_message_search)
        self.message_search_edit.returnPressed.connect(self.find_next_message_match)
        previous_match_button = QPushButton(tr("Anterior"))
        previous_match_button.clicked.connect(self.find_previous_message_match)
        next_match_button = QPushButton(tr("Próximo"))
        next_match_button.clicked.connect(self.find_next_message_match)
        message_search_row.addWidget(self.message_search_edit, 1)
        message_search_row.addWidget(previous_match_button)
        message_search_row.addWidget(next_match_button)
        self.last_message_search_query = ""
        self.thinking_panel = QWidget()
        thinking_layout = QVBoxLayout(self.thinking_panel)
        thinking_layout.setContentsMargins(0, 0, 0, 0)
        self.thinking_toggle = QPushButton(tr("Pensamento do modelo"))
        self.thinking_toggle.setCheckable(True)
        self.thinking_toggle.setEnabled(False)
        self.thinking_edit = QTextEdit()
        self.thinking_edit.setReadOnly(True)
        self.thinking_edit.setMaximumHeight(150)
        self.thinking_edit.hide()
        self.thinking_toggle.toggled.connect(self.thinking_edit.setVisible)
        thinking_layout.addWidget(self.thinking_toggle)
        thinking_layout.addWidget(self.thinking_edit)
        self.simple_mode_hidden_widgets.extend(
            [self.message_search_panel]
        )
        self.input_edit = MessageComposer()
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.setInterval(350)
        self.draft_timer.timeout.connect(self.save_current_draft)
        self.input_edit.textChanged.connect(self.draft_timer.start)
        self.input_edit.setObjectName("inputEdit")
        self.input_edit.setPlaceholderText(tr("Escreva uma mensagem ou arraste uma imagem…"))
        self.input_edit.image_files_added.connect(self.add_message_images)
        self.input_edit.clipboard_image_added.connect(self.add_clipboard_image)
        self.default_chat_font = self.messages_edit.font()
        attachment_row = QHBoxLayout()
        attach_button = QPushButton(tr("Anexar imagens"))
        attach_button.clicked.connect(self.choose_message_images)
        clear_attachments_button = QPushButton(tr("Limpar anexos"))
        clear_attachments_button.clicked.connect(self.clear_pending_images)
        self.attachment_label = QLabel(tr("Nenhuma imagem anexada"))
        self.attachment_preview = AttachmentPreview()
        self.attachment_preview.remove_requested.connect(self.remove_pending_image)
        attachment_row.addWidget(attach_button)
        attach_text = QPushButton(tr("Anexar texto"))
        attach_text.clicked.connect(self.attach_text)
        attachment_row.addWidget(attach_text)
        self.simple_mode_hidden_widgets.append(attach_text)
        attachment_row.addWidget(clear_attachments_button)
        attachment_row.addWidget(self.attachment_label, 1)
        self.send_button = QPushButton(tr("Enviar"))
        self.send_button.setObjectName("sendButton")
        self.send_button.clicked.connect(self.send_message)
        self.abort_button = QPushButton(tr("Parar geração"))
        self.abort_button.clicked.connect(self.abort_generation)
        self.abort_button.hide()
        self.status_label = QLabel("")
        self.speech = None
        for engine in speech_engine_order(QTextToSpeech.availableEngines()):
            speech = QTextToSpeech(engine, self)
            if speech.state() != QTextToSpeech.State.Error:
                self.speech = speech
                break
            speech.deleteLater()
        if self.speech is not None:
            self.apply_voice_settings()
            self.speech.stateChanged.connect(self.on_speech_state_changed)

        content.addLayout(model_layout)
        self.welcome_panel = QWidget()
        welcome_layout = QVBoxLayout(self.welcome_panel)
        welcome_layout.addStretch()
        self.mascot.attach("welcome", welcome_layout)
        self.welcome_title = QLabel()
        title_font = self.welcome_title.font()
        title_font.setPointSize(20)
        title_font.setBold(True)
        self.welcome_title.setFont(title_font)
        self.welcome_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome_layout.addWidget(self.welcome_title)
        self.welcome_instruction = QLabel()
        self.welcome_instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_instruction.setWordWrap(True)
        welcome_layout.addWidget(self.welcome_instruction)
        self.welcome_action = QPushButton()
        self.welcome_action.clicked.connect(self.start_from_welcome)
        welcome_layout.addWidget(self.welcome_action, alignment=Qt.AlignmentFlag.AlignHCenter)
        tutorial = QPushButton(tr("Primeiros passos"))
        tutorial.clicked.connect(lambda: self.mascot.feature("intro"))
        welcome_layout.addWidget(tutorial, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.dashboard = QGridLayout()
        welcome_layout.addLayout(self.dashboard)
        organize = QPushButton(tr("Organizar atalhos"))
        organize.clicked.connect(self.organize_dashboard)
        welcome_layout.addWidget(organize, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.refresh_dashboard()
        welcome_layout.addStretch()
        content.addWidget(self.welcome_panel, 1)

        self.chat_panel = QWidget()
        chat_layout = QVBoxLayout(self.chat_panel)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.addWidget(self.persona_panel)
        chat_layout.addWidget(self.thinking_panel)
        chat_layout.addWidget(self.message_search_panel)
        chat_layout.addWidget(self.messages_edit, 1)
        self.mascot.attach("chat", chat_layout)
        chat_layout.addLayout(attachment_row)
        chat_layout.addWidget(self.attachment_preview)
        chat_layout.addWidget(self.input_edit)
        send_controls = QHBoxLayout()
        send_controls.addWidget(self.send_button)
        send_controls.addWidget(self.continue_button)
        send_controls.addWidget(self.abort_button)
        chat_layout.addLayout(send_controls)
        content.addWidget(self.chat_panel, 1)
        content.addWidget(self.status_label)

        layout.addWidget(sidebar_panel, 1)
        layout.addLayout(content, 3)
        self.sidebar_layout = sidebar
        self.content_layout = content
        self.chat_layout = chat_layout

        self.games_tab = self.build_games_tab()
        self.tabs.addTab(self.games_tab, tr("Jogos"))
        self.apply_appearance()
        self.apply_simple_mode()
        self.vram_sampler = QTimer(self)
        self.vram_sampler.setInterval(500)
        self.vram_sampler.timeout.connect(self.sample_generation_vram)
        self.load_models()
        self.load_chats()
        if supports_desktop_tools() and self.database.get_adaptive_preferences().enabled:
            self.adaptive_probe.refresh(self.model_combo.currentText())

    def sample_generation_vram(self):
        if is_windows():
            usage = self.windows_vram.read() if self.windows_vram is not None else None
        elif sys.platform.startswith("linux"):
            from chat_local.gpu_monitor import read_metric

            readings = [read_metric(path.parent, path.name) for path in Path("/sys/class/drm").glob(
                "card[0-9]*/device/mem_info_vram_used"
            ) if path.parents[1].name[4:].isdigit()]
            measured = [value for value in readings if value is not None]
            usage = sum(measured) if measured else None
        else:
            return
        if usage is not None:
            self.generation_vram_peak = max(self.generation_vram_peak or 0, usage)

    def record_generation_metrics(self, model, latency, rate, counts):
        self.latest_generation_metrics = (model, latency, rate, counts)
        self.pending_generation_metrics = self.latest_generation_metrics

    def open_local_tool(self, name):
        from chat_local import local_tools

        dialog = getattr(local_tools, name)(self)
        try:
            dialog.exec()
            source = getattr(dialog, "source_message", None)
            if source is not None:
                chat_id, message_id = source
                with QSignalBlocker(self.chat_search), QSignalBlocker(self.tag_filter):
                    self.chat_search.clear()
                    self.tag_filter.setCurrentIndex(0)
                self.tabs.setCurrentWidget(self.chat_tab)
                if self.chat_id != chat_id:
                    self.open_chat_id(chat_id)
                self.load_chats()
                self.jump_to_message(message_id)
        finally:
            dialog.deleteLater()

    def open_updates(self):
        from chat_local.updates import UpdateDialog

        dialog = UpdateDialog(self)
        try:
            dialog.check_updates()
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_gpu_monitor(self):
        from chat_local.gpu_monitor import GpuMonitor

        monitor = self.findChild(GpuMonitor)
        if monitor is None:
            monitor = GpuMonitor(self)
        monitor.show()
        monitor.raise_()
        monitor.activateWindow()

    def record_guardian_event(self, disposition):
        self.database.record_guardian_result(disposition)

    def open_mobile(self):
        from chat_local.mobile.controller import MobileController
        from chat_local.mobile.dialog import MobileDialog

        if self.mobile is None:
            self.mobile = MobileController(self)
        dialog = MobileDialog(self, self.mobile)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_guardian(self):
        from chat_local.guardian_dialog import GuardianDialog

        dialog = GuardianDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_adaptive(self):
        dialog = AdaptiveDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def generation_limits(self, model, *, use_profile=True):
        preferences = self.database.get_adaptive_preferences()
        if preferences.enabled:
            self.adaptive_probe.refresh(model)
        return resolve_limits(
            preferences, self.adaptive_probe.generation_snapshot(), model, self.database.get_light_mode(),
            self.model_profile(model) if use_profile or preferences.enabled else None,
        )

    def open_light_mode_settings(self):
        enabled, context, reply = self.database.get_light_mode()
        dialog = ThemedDialog(self)
        dialog.setWindowTitle(tr("Configurar modo leve"))
        dialog.setMinimumWidth(410)
        layout = QVBoxLayout(dialog)
        toggle = QCheckBox(tr("Ativar modo leve no chat"))
        toggle.setChecked(enabled)
        layout.addWidget(toggle)
        fields = QWidget()
        form = QFormLayout(fields)

        context_limit = QSpinBox()
        context_limit.setRange(512, 16384)
        context_limit.setSingleStep(512)
        context_limit.setValue(context)
        form.addRow(tr("Contexto (tokens)"), context_limit)
        reply_limit = QSpinBox()
        reply_limit.setRange(32, 4096)
        reply_limit.setSingleStep(32)
        reply_limit.setValue(reply)
        form.addRow(tr("Resposta máxima (tokens)"), reply_limit)
        layout.addWidget(fields)

        explanation = QLabel(tr(
            "Um contexto menor pode economizar memória, mas deixa menos histórico disponível ao modelo. "
            "Um limite menor de resposta pode fazer o texto terminar mais cedo."
        ))
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText(tr("Salvar"))
        save_button.setProperty("primaryAction", True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancelar"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.database.save_light_mode(toggle.isChecked(), context_limit.value(), reply_limit.value())
        finally:
            dialog.deleteLater()

    def choose_interface_language(self):
        current = saved_language()
        selected, accepted = QInputDialog.getItem(
            self, tr("Idioma da interface"), tr("Idioma da interface"),
            list(LANGUAGES.values()), list(LANGUAGES).index(current), False,
        )
        if accepted and selected in LANGUAGES.values() and selected != LANGUAGES[current]:
            language = next(code for code, name in LANGUAGES.items() if name == selected)
            save_language(language)
            QMessageBox.information(
                self, tr("Idioma da interface"),
                tr("O novo idioma será aplicado ao reabrir o aplicativo."),
            )

    def set_simple_mode(self, enabled: bool):
        if enabled and self.chat_search.text():
            self.chat_search.clear()
        self.simple_mode = enabled
        self.database.save_simple_mode(enabled)
        self.apply_simple_mode()

    def apply_simple_mode(self):
        was_blocked = self.simple_mode_button.blockSignals(True)
        self.simple_mode_button.setChecked(self.simple_mode)
        self.simple_mode_button.blockSignals(was_blocked)
        self.simple_mode_button.setText(
            tr("Sair do modo simples") if self.simple_mode else tr("Modo simples")
        )
        for widget in self.simple_mode_hidden_widgets:
            widget.setVisible(not self.simple_mode)
        self.persona_panel.setVisible(not self.simple_mode and self.persona_toggle.isChecked())
        self.stop_speech_button.setVisible(self.stop_speech_button.isEnabled())

    def build_games_tab(self):
        page = QWidget()
        self.games_layout = QVBoxLayout(page)
        model_row = QHBoxLayout()
        model_label = QLabel(tr("Modelo para os jogos"))
        self.games_model_combo = QComboBox()
        model_label.setBuddy(self.games_model_combo)
        self.games_model_combo.setAccessibleName(model_label.text())
        self.games_model_combo.setPlaceholderText(tr("Nenhum modelo instalado."))
        model_row.addWidget(model_label)
        model_row.addWidget(self.games_model_combo, 1)
        manage = QPushButton(tr("Gerenciar modelos"))
        manage.clicked.connect(lambda: self.open_model_manager())
        model_row.addWidget(manage)
        self.games_layout.addLayout(model_row)
        self.mascot.attach("games", self.games_layout)

        games = (
            ("Xadrez", "Dispute uma partida de xadrez contra a IA.", self.open_chess),
            ("Estação em Dupla", "Combine pistas com o copiloto para abrir as portas.", self.open_coop_game),
            ("Museu das Coisas Perdidas", "Faça perguntas à testemunha e descubra o objeto e a sala.", self.open_museum),
            ("Ilha das Engrenagens", "Monte uma máquina em turnos, combinando símbolos com a IA.", self.open_gear_game),
        )
        if supports_desktop_tools():
            games += (
                ("Jogo da Velha", "Faça uma linha de três contra um modelo local.", self.open_tic_tac_toe),
                ("OpenPersona Society", "Observe ou administre uma sociedade com habitantes locais.", self.open_society),
            )
        self.games_grid = QGridLayout()
        for index, (name, description, launch) in enumerate(games):
            card = QWidget()
            card.setObjectName("gameCard")
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 14, 16, 14)
            card.setMinimumHeight(136)
            title = QLabel(tr(name))
            title_font = title.font()
            title_font.setPointSize(title_font.pointSize() + 3)
            title_font.setBold(True)
            title.setFont(title_font)
            title.setWordWrap(True)
            card_layout.addWidget(title)
            details = QLabel(tr(description))
            details.setWordWrap(True)
            card_layout.addWidget(details)
            card_layout.addStretch()
            play = QPushButton(tr("Jogar"))
            play.setObjectName("playGameButton")
            play.setAccessibleName(tr("Jogar {game}").format(game=tr(name)))
            play.clicked.connect(launch)
            card_layout.addWidget(play, alignment=Qt.AlignmentFlag.AlignLeft)
            self.games_grid.addWidget(card, index // 2, index % 2)
        self.games_grid.setColumnStretch(0, 1)
        self.games_grid.setColumnStretch(1, 1)
        self.games_layout.addLayout(self.games_grid)
        self.games_layout.addStretch()
        return page

    def update_games_models(self):
        selected = self.games_model_combo.currentText() or self.model_combo.currentText()
        self.games_model_combo.clear()
        self.games_model_combo.addItems(self.installed_models)
        if selected in self.installed_models:
            self.games_model_combo.setCurrentText(selected)

    def selected_game_model(self):
        if self.tabs.currentWidget() is self.games_tab:
            return self.games_model_combo.currentText()
        return self.model_combo.currentText()

    def open_coop_game(self):
        from chat_local.coop_game import CoopGameDialog

        self.open_model_game(CoopGameDialog, tr("Estação em Dupla"))

    def open_museum(self):
        from chat_local.museum import MuseumDialog

        self.open_model_game(MuseumDialog, tr("Museu das Coisas Perdidas"))

    def open_gear_game(self):
        from chat_local.gear_game import GearGameDialog

        self.open_model_game(GearGameDialog, tr("Ilha das Engrenagens"))

    def open_tic_tac_toe(self):
        from chat_local.tic_tac_toe import TicTacToeDialog

        self.open_model_game(TicTacToeDialog, tr("Jogo da Velha"))

    def open_society(self):
        from chat_local.society.ui import SocietyDialog

        try:
            dialog = SocietyDialog(self, self.selected_game_model())
        except (sqlite3.Error, OSError):
            QMessageBox.warning(self, "OpenPersona Society", tr("Não foi possível abrir as sociedades salvas."))
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_model_game(self, dialog_type, title):
        model = self.selected_game_model()
        if model not in self.installed_models:
            QMessageBox.information(
                self, title, tr("Selecione um modelo instalado para jogar."),
            )
            return
        dialog = dialog_type(self, self.ollama, model)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_chess(self):
        model = self.selected_game_model()
        if self.tabs.currentWidget() is self.games_tab and not model:
            QMessageBox.information(self, tr("Xadrez"), tr("Selecione um modelo instalado para jogar."))
            return
        if self.chess_dialog is None:
            try:
                from chat_local.chess_game import ChessDialog
            except ModuleNotFoundError as exc:
                if exc.name != "Chessnut":
                    raise
                QMessageBox.warning(
                    self, tr("Xadrez"),
                    tr("O tabuleiro precisa do Chessnut. Reinstale as dependências com pip install -e ."),
                )
                return
            personas = self.chess_guests if supports_desktop_tools() else None
            self.chess_dialog = ChessDialog(self, self.ollama, self.installed_models, model, personas=personas)
        elif self.tabs.currentWidget() is self.games_tab and not self.chess_dialog.waiting:
            with QSignalBlocker(self.chess_dialog.models):
                self.chess_dialog.models.clear()
                self.chess_dialog.models.addItems(self.installed_models)
                self.chess_dialog.models.setCurrentText(model)
            self.chess_dialog.refresh_board()
        self.chess_dialog.refresh_guests()
        self.chess_dialog.show()
        self.chess_dialog.raise_()
        self.chess_dialog.activateWindow()

    def chess_guests(self):
        for persona in self.database.list_persona_templates():
            yield {**persona, "source": "persona", "label": persona["name"]}
        for chat in self.database.list_chats(hidden=False):
            yield {
                "id": chat["id"], "source": "chat", "name": chat["title"],
                "label": tr("Chat · {name}").format(name=chat["title"]),
                "settings": {key: chat[key] for key in ("model", "system_prompt", "temperature")},
            }

    def open_appearance_settings(self):
        dialog = AppearanceDialog(self, self.appearance_settings, mascot_preferences=self.mascot.preferences)
        dialog.preview_changed.connect(self.apply_appearance)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            settings = dialog.values()
            try:
                self.database.save_appearance_settings(
                    **{
                        **settings,
                        "font_size": int(settings["font_size"]),
                        "background_opacity": int(settings["background_opacity"]),
                    }
                )
            except sqlite3.Error as exc:
                QMessageBox.warning(self, tr("Aparência"), f"Não foi possível salvar as preferências: {exc}")
            else:
                self.appearance_settings = self.database.get_appearance_settings()
        self.apply_appearance()

    def apply_appearance(self, settings: dict[str, str] | None = None):
        settings = self.appearance_settings if settings is None else settings
        self.active_appearance_settings = settings
        style = window_styles(settings)
        if self.styleSheet() != style:
            self.setStyleSheet(style)
        self.root_widget.set_appearance(settings)
        for dialog in self.findChildren(ThemedDialog):
            if dialog.isVisible():
                dialog.apply_dialog_appearance(settings)
        _, theme_colors = THEMES[settings["theme"]]
        link_color = QColor(theme_colors[2]) if theme_colors else self.palette().color(QPalette.ColorRole.WindowText)
        self.messages_edit.set_link_color(link_color)

        _, (spacing, margin, editor_height, icon_size, _) = DENSITIES[settings["density"]]
        self.columns.setDirection(
            QBoxLayout.Direction.LeftToRight
            if settings["sidebar_position"] == "left"
            else QBoxLayout.Direction.RightToLeft
        )
        self.columns.setContentsMargins(margin, margin, margin, margin)
        self.columns.setSpacing(spacing)
        self.sidebar_layout.setSpacing(min(spacing, 6))
        self.content_layout.setSpacing(spacing)
        self.chat_layout.setSpacing(spacing)
        self.games_layout.setContentsMargins(margin, margin, margin, margin)
        self.games_layout.setSpacing(spacing)
        self.games_grid.setSpacing(spacing)
        self.chat_list.setIconSize(QSize(icon_size, icon_size))
        self.composer_height = editor_height
        self.fit_composer_height()

        font = QFont(self.default_chat_font)
        if settings["font_family"]:
            font.setFamily(settings["font_family"])
        font.setPointSize(int(settings["font_size"]))
        for editor in (self.messages_edit, self.input_edit, self.thinking_edit):
            editor.setFont(font)
            editor.document().setDefaultFont(font)

    def update_welcome(self):
        has_chat = self.chat_id is not None
        if self.hide_chat_action is not None:
            self.hide_chat_action.setEnabled(has_chat)
        self.welcome_panel.setVisible(not has_chat)
        self.chat_panel.setVisible(has_chat)
        self.persona_toggle.setEnabled(has_chat)
        if has_chat:
            return

        if self.ollama_unreachable:
            title = tr("Conecte o Ollama")
            instruction = (
                tr("Inicie o Ollama no seu computador. Depois, abra Gerenciar modelos "
                "para tentar a conexão novamente.")
            )
            action = tr("Gerenciar modelos")
        elif not self.installed_models:
            title = tr("Baixe seu primeiro modelo")
            instruction = tr("Abra Gerenciar modelos e escolha um modelo do Ollama para conversar.")
            action = tr("Gerenciar modelos")
        else:
            title = tr("Comece uma conversa")
            instruction = tr("O modelo selecionado acima está pronto para o seu primeiro chat.")
            action = tr("Criar conversa")
        self.welcome_title.setText(title)
        self.welcome_instruction.setText(instruction)
        self.welcome_action.setText(action)

    def start_from_welcome(self):
        if self.ollama_unreachable or not self.installed_models:
            self.open_model_manager()
            return
        self.create_chat()
        if self.chat_id is not None:
            self.input_edit.setFocus()

    def open_model_manager(self, *, preferred_model: str = "") -> list[str] | None:
        dialog = ModelManagerDialog(self, self.ollama)
        dialog.model_name.setText(preferred_model)
        try:
            dialog.mascot_activity.connect(self.mascot.state)
            dialog.exec()
            if dialog.models is not None:
                names = [name for name, _ in dialog.models]
                self.installed_models = names
                self.ollama_unreachable = False
                selected = self.model_combo.currentText()
                with QSignalBlocker(self.model_combo):
                    self.model_combo.clear()
                    self.model_combo.addItems(names)
                    if selected and self.model_combo.findText(selected) == -1:
                        self.model_combo.addItem(selected)
                    if selected:
                        self.model_combo.setCurrentText(selected)
                self.update_games_models()
                self.update_welcome()
                self.status_label.clear()
                return names
        finally:
            dialog.deleteLater()

    def load_models(self):
        self.mascot.state("loading")
        try:
            models = self.ollama.list_models()
            self.installed_models = models
            self.ollama_unreachable = False
            self.model_combo.clear()
            self.model_combo.addItems(models)
            self.status_label.clear()
            self.mascot.state("greet")
        except OllamaError as exc:
            self.ollama_unreachable = True
            self.status_label.setText(tr(str(exc)))
            self.mascot.state("tilt")
        self.update_games_models()
        self.update_welcome()

    def open_model_activity(self, study, source=""):
        dialog = ModelActivity(self, study, source=source)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def attach_text(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Anexar texto"), "", "TXT / Markdown (*.txt *.md *.markdown)")
        if not path:
            return
        try:
            with Path(path).open("rb") as file:
                data = file.read(65537)
            if len(data) > 65536 or b"\0" in data:
                raise ValueError
            text = data.decode("utf-8-sig")
        except (OSError, ValueError):
            QMessageBox.warning(self, tr("Anexar texto"), tr("Escolha um arquivo UTF-8 de até 64 KiB."))
            return
        preview, ok = QInputDialog.getMultiLineText(self, tr("Anexar texto"), Path(path).name, text)
        if ok and preview.strip():
            self.insert_dashboard_prompt(f"{Path(path).name}\n\n{preview}")

    def summarize_conversation(self):
        if self.chat_id is None:
            return
        text = "\n\n".join(f"{row['role']}: {row['content']}" for row in self.database.list_context_messages(self.chat_id))
        if not text.strip():
            return
        dialog = ModelActivity(self, source=text, summary=True)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.summary_text:
                self.insert_dashboard_prompt(dialog.summary_text)
        finally:
            dialog.deleteLater()

    def model_profile(self, model):
        row = self.database.connection.execute(
            "SELECT value FROM settings WHERE key = ?", ("model_profile:" + model,),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def edit_model_profile(self):
        model = self.model_combo.currentText()
        if not model:
            return
        options = [tr(label) for label in ("Usar Modo leve global", "Respostas rápidas", "Conversas longas")]
        profiles = [None, (2048, 256), (8192, 1024)]
        profile = self.model_profile(model)
        selected, ok = QInputDialog.getItem(
            self, tr("Perfil do modelo"), model, options,
            profiles.index(tuple(profile) if profile else None), False,
        )
        if ok:
            value = profiles[options.index(selected)]
            with self.database.connection as db:
                db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                           ("model_profile:" + model, json.dumps(value)))

    def open_projects(self):
        from chat_local.projects import ProjectsDialog

        dialog = ProjectsDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def edit_persona_memory(self):
        templates = self.database.list_persona_templates()
        if not templates:
            QMessageBox.information(self, tr("Memória da persona"), tr("Salve uma persona na biblioteca primeiro."))
            return
        labels = [f"{entry['name']} · {entry['id']}" for entry in templates]
        choice, ok = QInputDialog.getItem(self, tr("Memória da persona"), tr("Persona"), labels, 0, False)
        if not ok:
            return
        persona = templates[labels.index(choice)]["id"]
        db = self.database.connection
        current = db.execute("SELECT body FROM persona_memory WHERE persona_id = ?", (persona,)).fetchone()
        body, ok = QInputDialog.getMultiLineText(
            self, tr("Memória da persona"),
            tr("Escreva o que lembrar em conversas iniciadas com esta persona. Apague o texto para limpar."),
            current["body"] if current else "",
        )
        if ok:
            with db:
                if body.strip():
                    db.execute("INSERT OR REPLACE INTO persona_memory VALUES (?, ?)", (persona, body.strip()))
                else:
                    db.execute("DELETE FROM persona_memory WHERE persona_id = ?", (persona,))

    def edit_persona_prompt(self):
        prompt = edit_persona(self, self.system_edit.toPlainText())
        if prompt is not None:
            self.system_edit.setPlainText(prompt)

    def dashboard_entries(self):
        entries = {
            "models": (tr("Gerenciar modelos"), self.open_model_manager),
            "personas": (tr("Biblioteca de personas"), self.open_persona_library),
            "appearance": (tr("Aparência"), self.open_appearance_settings),
            "games": (tr("Jogos"), lambda: self.tabs.setCurrentIndex(1)),
        }
        for key, title, prompt in local_extensions(self.data_dir / "extensions"):
            entries[key] = (title, lambda text=prompt: self.insert_dashboard_prompt(text))
        return entries

    def refresh_dashboard(self):
        entries = self.dashboard_entries()
        preferences = dashboard_preferences()
        order = dict.fromkeys([*preferences, *entries])
        while self.dashboard.count():
            self.dashboard.takeAt(0).widget().deleteLater()
        visible = [key for key in order if key in entries and preferences.get(key, True)]
        for index, key in enumerate(visible):
            label, launch = entries[key]
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, action=launch: action())
            self.dashboard.addWidget(button, index // 2, index % 2)

    def organize_dashboard(self):
        entries = self.dashboard_entries()
        preferences = dashboard_preferences()
        order = dict.fromkeys([*preferences, *entries])
        if edit_dashboard(self, [
            (key, entries[key][0], preferences.get(key, True)) for key in order if key in entries
        ]):
            self.refresh_dashboard()

    def insert_dashboard_prompt(self, prompt):
        if self.chat_id is None:
            self.create_chat()
        if self.chat_id is not None:
            self.input_edit.moveCursor(QTextCursor.MoveOperation.End)
            if self.input_edit.toPlainText().strip():
                self.input_edit.insertPlainText("\n\n")
            self.input_edit.insertPlainText(prompt)
            self.input_edit.setFocus()

    def open_prompt_library(self):
        dialog = PromptLibrary(self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            self.insert_dashboard_prompt(dialog.rendered_prompt)
        finally:
            dialog.deleteLater()

    def edit_tags(self):
        if self.chat_id is None:
            QMessageBox.information(self, tr("Etiquetas da conversa"), tr("Selecione uma conversa."))
            return
        db = self.database.connection
        tags = [row[0] for row in db.execute(
            "SELECT tag FROM chat_tags WHERE chat_id=? ORDER BY tag", (self.chat_id,),
        )]
        value, accepted = QInputDialog.getText(
            self, tr("Etiquetas da conversa"), tr("Separe as etiquetas por vírgulas"), text=", ".join(tags),
        )
        if accepted:
            with db:
                db.execute("DELETE FROM chat_tags WHERE chat_id=?", (self.chat_id,))
                db.executemany("INSERT INTO chat_tags VALUES (?,?)", [
                    (self.chat_id, tag) for tag in {word.strip() for word in value.split(",")} if tag
                ])
            self.load_chats()

    def load_chats(self, *_):
        hidden = False if self.hide_chat_action is not None else None
        selected_chat_id = self.chat_id
        hidden_shortcut = False
        if selected_chat_id is None:
            selected_chat_id = self.initial_chat_id
            self.initial_chat_id = None
            if selected_chat_id is not None:
                chat = self.database.get_chat(selected_chat_id)
                if chat is None:
                    QMessageBox.warning(
                        self, tr("Atalho"), tr("A conversa vinculada a este atalho não existe mais."),
                    )
                    selected_chat_id = None
                elif hidden is False and chat["is_hidden"]:
                    hidden_shortcut = True
                    selected_chat_id = None
        query = self.chat_search.text().strip().casefold()
        selected_item = None
        self.chat_list.clear()
        db = self.database.connection
        tag = self.tag_filter.currentData()
        with QSignalBlocker(self.tag_filter):
            self.tag_filter.clear()
            self.tag_filter.addItem(tr("Todas as etiquetas"), None)
            for row in db.execute(
                """
                SELECT DISTINCT tag FROM chat_tags JOIN chats ON chats.id = chat_tags.chat_id
                WHERE ? IS NULL OR is_hidden = ? ORDER BY tag
                """,
                (hidden, hidden),
            ):
                self.tag_filter.addItem(row[0], row[0])
            self.tag_filter.setCurrentIndex(max(0, self.tag_filter.findData(tag)))
        self.tag_filter.setVisible(self.tag_filter.count() > 1)
        tag = self.tag_filter.currentData()
        matching = {row[0] for row in db.execute("SELECT chat_id FROM chat_tags WHERE tag=?", (tag,))}
        for chat in self.database.list_chats(hidden=hidden):
            if tag and chat["id"] not in matching:
                continue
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
                selected_item = item
        if selected_item is None and selected_chat_id is None:
            selected_item = self.chat_list.item(0)
        if selected_item is not None:
            self.chat_list.setCurrentItem(selected_item)
            if selected_item.data(256) != self.chat_id:
                self.open_chat(selected_item)
        self.update_welcome()
        if hidden_shortcut:
            self.status_label.setText(tr("A conversa deste atalho está em Conversas ocultas."))

    def toggle_chat_favorite(self, enabled: bool):
        if self.chat_id is None:
            self.favorite_chat_button.setChecked(False)
            return
        self.is_favorite = enabled
        self.database.set_chat_favorite(self.chat_id, enabled)
        self.favorite_chat_button.setText(
            tr("★ Remover dos favoritos") if enabled else tr("☆ Favoritar conversa")
        )
        self.load_chats()

    def open_new_chat_menu(self):
        menu = QMenu(self)
        menu.addAction(tr("Chat em branco"), lambda: self.create_chat())
        menu.addSeparator()
        templates = (
            (
                tr("Conversa rápida"),
                "Você é uma companhia de conversa leve e natural. Responda com rapidez "
                "e poucas frases, sem repetir ideias nem fazer introduções longas. "
                "Faça uma pergunta simples quando quiser manter a conversa.",
                True,
            ),
            (
                tr("Programador"),
                "Você é um assistente de programação. Explique soluções com clareza, "
                "sugira código legível e ajude a investigar erros.",
                False,
            ),
            (
                tr("Professor"),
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
        menu.addSeparator()
        menu.addAction(tr("Biblioteca de personas…"), self.open_persona_library)
        button = self.sender()
        if isinstance(button, QPushButton):
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def open_persona_library(self):
        model = self.model_combo.currentText()
        settings = None
        if self.chat_id is not None and model:
            settings = {
                "model": model,
                "system_prompt": self.system_edit.toPlainText().strip(),
                "temperature": self.temperature_edit.value(),
                "icon_path": self.icon_path,
                "fast_mode": self.fast_mode,
                "block_repetitive_thinking": self.block_repetitive_thinking,
                "voice_language": self.persona_voice_language,
                "voice_id": self.persona_voice_id,
            }
        dialog = PersonaLibrary(
            self, self.database, self.title_edit.text(), settings, self.installed_models,
        )
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                template = dialog.selected_template()
                if template is not None:
                    if template.get("official"):
                        self.mascot.converse()
                    else:
                        self.create_chat_from_persona(template)
        finally:
            dialog.deleteLater()

    def create_chat_from_persona(self, template: dict):
        model = template["settings"]["model"]
        if model not in self.installed_models:
            notice = QMessageBox(self)
            notice.setWindowTitle(tr("Modelo preferido indisponível"))
            notice.setIcon(QMessageBox.Icon.Warning)
            notice.setTextFormat(Qt.TextFormat.PlainText)
            notice.setText(tr("O modelo {model} não aparece na lista de modelos instalados.").format(model=model))
            manage = notice.addButton(tr("Gerenciar modelos"), QMessageBox.ButtonRole.ActionRole)
            notice.addButton(QMessageBox.StandardButton.Cancel)
            notice.exec()
            if notice.clickedButton() != manage:
                return
            models = self.open_model_manager(preferred_model=model)
            if models is None or model not in models:
                return
        previous_chat = getattr(self, "chat_id", None)
        settings = {key: value for key, value in template["settings"].items() if key != "mobile_profile"}
        self.create_chat(template["name"], **settings)
        if "id" in template and self.chat_id is not None and self.chat_id != previous_chat:
            db = self.database.connection
            with db:
                db.execute("INSERT INTO chat_personas VALUES (?, ?)", (self.chat_id, template["id"]))

    def create_chat(
        self,
        title: str | None = None,
        system_prompt: str = "",
        fast_mode: bool = False,
        block_repetitive_thinking: bool = True,
        *,
        model: str | None = None,
        temperature: float = 0.7,
        icon_path: str = "",
        voice_language: str = "",
        voice_id: str = "",
    ):
        if model is None:
            model = self.model_combo.currentText()
        if not model:
            QMessageBox.warning(self, tr("Modelo"), tr("Nenhum modelo Ollama disponivel."))
            return
        if self.model_combo.findText(model) < 0:
            QMessageBox.warning(self, tr("Modelo indisponível"), tr("O modelo {model} não está disponível no Ollama.").format(model=model))
            return
        self.tag_filter.setCurrentIndex(0)
        self.chat_search.clear()
        chat_id = self.database.create_chat(
            tr("Novo chat") if title is None else title,
            model,
            system_prompt,
            temperature=temperature,
            icon_path=icon_path,
            fast_mode=fast_mode,
            block_repetitive_thinking=block_repetitive_thinking,
            voice_language=voice_language,
            voice_id=voice_id,
        )
        self.switch_chat_draft(chat_id)
        self.load_chats()
        self.open_chat(self.chat_list.currentItem())
        if self.simple_mode:
            self.input_edit.setFocus()
        else:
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
            tr("Renomear conversa"),
            tr("Nome da conversa:"),
            text=chat["title"],
        )
        if not accepted:
            return
        title = title.strip()
        if not title:
            QMessageBox.information(self, tr("Nome inválido"), tr("O nome não pode ficar vazio."))
            return
        self.database.update_chat(
            self.chat_id,
            title,
            chat["model"],
            chat["system_prompt"],
            chat["temperature"],
            chat["icon_path"],
            bool(chat["fast_mode"]),
            bool(chat["block_repetitive_thinking"]),
            bool(chat["is_favorite"]),
            chat["voice_language"],
            chat["voice_id"],
        )
        self.title_edit.setText(title)
        self.load_chats()

    def create_desktop_shortcut(self):
        if self.chat_id is None:
            QMessageBox.information(
                self,
                tr("Criar atalho"),
                tr("Selecione uma conversa antes de criar o atalho."),
            )
            return

        chat = self.database.get_chat(self.chat_id)
        if chat is None:
            return

        try:
            shortcut_path = write_chat_shortcut(
                get_desktop_directory(), chat["title"], self.chat_id, chat["icon_path"],
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                tr("Falha ao criar atalho"),
                f"Não foi possível criar o atalho: {exc}",
            )
            return

        QMessageBox.information(
            self,
            tr("Atalho criado"),
            f"O atalho foi criado em:\n{shortcut_path}",
        )

    def set_fast_mode(self, enabled: bool):
        self.fast_mode = enabled
        if self.chat_id is not None:
            self.database.set_chat_fast_mode(self.chat_id, enabled)

    def set_repetitive_thinking_block(self, enabled: bool):
        self.block_repetitive_thinking = enabled
        if self.chat_id is not None:
            self.database.set_block_repetitive_thinking(
                self.chat_id,
                enabled,
            )

    def save_current_draft(self):
        self.draft_timer.stop()
        if self.chat_id is not None:
            self.database.save_draft(self.chat_id, self.input_edit.toPlainText())

    def switch_chat_draft(self, chat_id):
        if self.chat_id == chat_id:
            return
        self.save_current_draft()
        self.chat_id = chat_id
        with QSignalBlocker(self.input_edit):
            self.input_edit.setPlainText(self.database.get_draft(chat_id) if chat_id is not None else "")

    def open_chat(self, item):
        if item is not None:
            self.open_chat_id(item.data(256))

    def open_chat_id(self, chat_id):
        chat = self.database.get_chat(chat_id)
        if chat is None:
            return
        self.stop_speech()
        self.switch_chat_draft(chat_id)
        self.update_welcome()
        self.is_favorite = bool(chat["is_favorite"])
        self.favorite_chat_button.blockSignals(True)
        self.favorite_chat_button.setChecked(bool(chat["is_favorite"]))
        self.favorite_chat_button.setText(
            tr("★ Remover dos favoritos")
            if chat["is_favorite"]
            else tr("☆ Favoritar conversa")
        )
        self.favorite_chat_button.blockSignals(False)
        self.title_edit.setText(chat["title"])
        self.system_edit.setPlainText(chat["system_prompt"])
        self.temperature_edit.setValue(chat["temperature"])
        self.fast_mode = bool(chat["fast_mode"])
        self.block_repetitive_thinking = bool(
            chat["block_repetitive_thinking"]
        )
        with QSignalBlocker(self.fast_mode_checkbox):
            self.fast_mode_checkbox.setChecked(self.fast_mode)
        with QSignalBlocker(self.block_repetitive_thinking_checkbox):
            self.block_repetitive_thinking_checkbox.setChecked(self.block_repetitive_thinking)
        self.persona_voice_id = chat["voice_id"]
        self.persona_voice_language = chat["voice_language"]
        self.update_persona_voice_button()
        self.apply_chat_voice_settings()
        self.set_icon_path(chat["icon_path"])
        self.clear_pending_images()
        model = chat["model"]
        self.model_combo.setCurrentIndex(
            self.model_combo.findText(model) if model in self.installed_models else -1
        )
        self.status_label.setText(
            "" if model in self.installed_models else
            tr("O modelo {model} está indisponível. Escolha outro ou abra Gerenciar modelos.")
            .format(model=model)
        )
        self.render_current_chat()
        self.refresh_continue_button()

    def render_current_chat(self, keep_thinking_open: bool = False):
        thinking_was_open = keep_thinking_open and self.thinking_toggle.isChecked()
        messages = self.database.list_messages(self.chat_id)
        self.messages_edit.clear()
        document = self.messages_edit.document()
        avatar = QPixmap(self.icon_path) if self.icon_path else QPixmap()
        self.response_avatar_html = ""
        if not avatar.isNull():
            avatar = avatar.scaled(
                24, 24, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            image_url = QUrl("openpersona-avatar://response")
            document.addResource(QTextDocument.ResourceType.ImageResource, image_url, avatar.toImage())
            self.response_avatar_html = '<img src="openpersona-avatar://response" style="vertical-align: middle"> &nbsp;'
        self.message_positions = {}
        latest_thinking = ""
        cutoff = max((message["id"] for message in messages if message["context_reset"]), default=0)
        for message in messages:
            if message["context_reset"]:
                self.messages_edit.append(f'<p align="center"><i>{tr("Contexto da persona reiniciado.")}</i></p>')
                latest_thinking = ""
                continue
            self.append_message(
                message["role"],
                message["content"],
                json.loads(message["image_paths"]),
                bool(message["interrupted"]),
                message_id=message["id"],
                can_regenerate=message["id"] == messages[-1]["id"],
                in_context=message["id"] > cutoff,
            )
            if message["role"] == "assistant" and message["thinking"]:
                latest_thinking = message["thinking"]
        self.show_saved_thinking(latest_thinking)
        if latest_thinking and thinking_was_open:
            self.thinking_toggle.setChecked(True)

    def reset_message_search(self, query: str):
        self.last_message_search_query = ""

    def find_next_message_match(self):
        self.find_message_match(backward=False)

    def find_previous_message_match(self):
        self.find_message_match(backward=True)

    def find_message_match(self, backward: bool):
        query = self.message_search_edit.text()
        if not query:
            self.status_label.setText(tr("Digite o texto que deseja localizar."))
            return

        cursor = self.messages_edit.textCursor()
        if query != self.last_message_search_query:
            cursor = QTextCursor(self.messages_edit.document())
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.last_message_search_query = query
        if backward:
            match = self.messages_edit.document().find(
                query,
                cursor,
                QTextDocument.FindFlag.FindBackward,
            )
        else:
            match = self.messages_edit.document().find(query, cursor)
        if match.isNull():
            cursor = QTextCursor(self.messages_edit.document())
            cursor.movePosition(
                QTextCursor.MoveOperation.End
                if backward
                else QTextCursor.MoveOperation.Start
            )
            if backward:
                match = self.messages_edit.document().find(
                    query,
                    cursor,
                    QTextDocument.FindFlag.FindBackward,
                )
            else:
                match = self.messages_edit.document().find(query, cursor)
        if match.isNull():
            self.status_label.setText(tr("Texto não encontrado nesta conversa."))
            return
        self.messages_edit.setTextCursor(match)
        self.messages_edit.ensureCursorVisible()
        self.status_label.setText(tr("Correspondência encontrada."))

    def refresh_continue_button(self):
        messages = (
            self.database.list_context_messages(self.chat_id)
            if self.chat_id is not None
            else []
        )
        can_continue = bool(
            messages
            and messages[-1]["role"] == "assistant"
            and messages[-1]["interrupted"]
            and self.worker_thread is None
        )
        self.continue_button.setEnabled(can_continue)
        self.continue_button.setVisible(can_continue)

    def show_saved_thinking(self, thinking: str):
        self.thinking_edit.setPlainText(thinking)
        self.thinking_toggle.setChecked(False)
        self.thinking_toggle.setEnabled(bool(thinking))
        self.thinking_toggle.setText(
            "Ver pensamento do modelo" if thinking else tr("Pensamento não disponível")
        )

    @staticmethod
    def voice_identifier(voice) -> str:
        return f"{voice.locale().name()}::{voice.name()}"

    def apply_voice_settings(self, settings: dict[str, str] | None = None):
        if self.speech is None:
            return
        settings = settings or self.voice_settings
        locales = self.speech.availableLocales()
        language = settings["language"]
        locale = next(
            (available for available in locales if available.name() == language),
            None,
        )
        if locale is None:
            locale = next(
                (available for available in locales if available.name() == "pt_BR"),
                self.speech.locale(),
            )
        self.speech.setLocale(locale)

        voices = self.speech.availableVoices()
        selected_voice = next(
            (
                voice
                for voice in voices
                if self.voice_identifier(voice) == settings["voice_id"]
            ),
            None,
        )
        if selected_voice is None and locale.name() == "pt_BR":
            selected_voice = next(
                (voice for voice in voices if voice.name() == "Portuguese (Brazil)"),
                None,
            )
        if selected_voice is not None:
            self.speech.setVoice(selected_voice)
        self.speech.setRate(float(settings["rate"]))
        self.speech.setPitch(float(settings["pitch"]))
        self.speech.setVolume(float(settings["volume"]))

    def open_voice_settings(self):
        if self.speech is None:
            QMessageBox.warning(
                self,
                tr("Voz indisponível"),
                tr("Não há um mecanismo de voz instalado. Instale e configure "
                "o Speech Dispatcher com vozes disponíveis."),
            )
            return

        locales = self.speech.availableLocales()
        if not locales:
            QMessageBox.warning(
                self,
                tr("Vozes indisponíveis"),
                tr("O mecanismo de voz não encontrou idiomas instalados."),
            )
            return

        self.stop_speech()
        dialog = ThemedDialog(self)
        dialog.setWindowTitle(tr("Configurar voz"))
        form = QFormLayout(dialog)

        language_combo = QComboBox()
        for locale in sorted(
            locales,
            key=lambda available: (
                available.nativeLanguageName().casefold(),
                available.name(),
            ),
        ):
            language_name = locale.nativeLanguageName() or locale.name()
            language_combo.addItem(
                f"{language_name} ({locale.name()})",
                locale.name(),
            )
        language_index = language_combo.findData(self.voice_settings["language"])
        if language_index < 0:
            language_index = language_combo.findData("pt_BR")
        language_combo.setCurrentIndex(max(0, language_index))
        form.addRow(tr("Idioma"), language_combo)

        voice_combo = QComboBox()

        def populate_voices():
            language = language_combo.currentData()
            locale = next(
                (available for available in locales if available.name() == language),
                None,
            )
            if locale is None:
                return
            self.speech.setLocale(locale)
            voice_combo.clear()
            for voice in self.speech.availableVoices():
                voice_combo.addItem(voice.name(), self.voice_identifier(voice))

            desired_voice = self.voice_settings["voice_id"]
            voice_index = voice_combo.findData(desired_voice)
            if voice_index < 0:
                current_voice_id = self.voice_identifier(self.speech.voice())
                voice_index = voice_combo.findData(current_voice_id)
            if voice_index >= 0:
                voice_combo.setCurrentIndex(voice_index)

        populate_voices()
        language_combo.currentIndexChanged.connect(populate_voices)
        form.addRow(tr("Voz instalada"), voice_combo)

        rate = QDoubleSpinBox()
        rate.setRange(-1, 1)
        rate.setSingleStep(0.1)
        rate.setValue(float(self.voice_settings["rate"]))
        form.addRow(tr("Velocidade"), rate)

        pitch = QDoubleSpinBox()
        pitch.setRange(-1, 1)
        pitch.setSingleStep(0.1)
        pitch.setValue(float(self.voice_settings["pitch"]))
        form.addRow(tr("Tom"), pitch)

        volume = QSpinBox()
        volume.setRange(0, 100)
        volume.setSingleStep(5)
        volume.setSuffix("%")
        volume.setValue(round(float(self.voice_settings["volume"]) * 100))
        form.addRow(tr("Volume"), volume)

        auto_read = QCheckBox(tr("Ler respostas automaticamente"))
        auto_read.setChecked(self.voice_settings["auto_read"] == "1")
        form.addRow(auto_read)

        def current_settings() -> dict[str, str | bool]:
            return {
                "language": language_combo.currentData(),
                "voice_id": voice_combo.currentData() or "",
                "rate": str(rate.value()),
                "pitch": str(pitch.value()),
                "volume": str(volume.value() / 100),
                "auto_read": auto_read.isChecked(),
            }

        preview_button = QPushButton(tr("Testar voz"))
        preview_button.setObjectName("previewVoiceButton")

        def preview_voice():
            self.apply_voice_settings(current_settings())
            self.speech.say("Olá! Esta é uma prévia da voz selecionada.")

        preview_button.clicked.connect(preview_voice)
        form.addRow(preview_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primaryAction", True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.stop_speech()
            self.apply_chat_voice_settings()
            return

        self.stop_speech()
        selected_settings = current_settings()
        self.database.save_voice_settings(
            selected_settings["language"],
            selected_settings["voice_id"],
            float(selected_settings["rate"]),
            float(selected_settings["pitch"]),
            float(selected_settings["volume"]),
            bool(selected_settings["auto_read"]),
        )
        self.voice_settings = self.database.get_voice_settings()
        self.apply_chat_voice_settings()

    def apply_chat_voice_settings(self):
        settings = self.voice_settings.copy()
        if self.chat_id is not None:
            chat = self.database.get_chat(self.chat_id)
            if chat is not None and chat["voice_id"]:
                settings["voice_id"] = chat["voice_id"]
                settings["language"] = chat["voice_language"]
        self.apply_voice_settings(settings)

    def open_persona_voice_settings(self):
        if self.chat_id is None:
            QMessageBox.information(
                self,
                tr("Voz da persona"),
                tr("Selecione uma conversa antes de escolher uma voz."),
            )
            return
        if self.speech is None:
            QMessageBox.warning(
                self,
                tr("Voz indisponível"),
                tr("Não há um mecanismo de voz instalado."),
            )
            return

        chat = self.database.get_chat(self.chat_id)
        if chat is None:
            return
        locales = self.speech.availableLocales()
        if not locales:
            QMessageBox.warning(
                self,
                tr("Vozes indisponíveis"),
                tr("O mecanismo de voz não encontrou idiomas instalados."),
            )
            return

        self.stop_speech()
        dialog = ThemedDialog(self)
        dialog.setWindowTitle(tr("Voz da persona"))
        form = QFormLayout(dialog)
        use_default = QCheckBox(tr("Usar a voz padrão"))
        use_default.setChecked(not bool(chat["voice_id"]))
        form.addRow(use_default)

        language_combo = QComboBox()
        for locale in sorted(
            locales,
            key=lambda available: (
                available.nativeLanguageName().casefold(),
                available.name(),
            ),
        ):
            language_name = locale.nativeLanguageName() or locale.name()
            language_combo.addItem(
                f"{language_name} ({locale.name()})",
                locale.name(),
            )
        selected_language = chat["voice_language"] or self.voice_settings["language"]
        language_index = language_combo.findData(selected_language)
        if language_index < 0:
            language_index = language_combo.findData("pt_BR")
        language_combo.setCurrentIndex(max(0, language_index))
        form.addRow(tr("Idioma"), language_combo)

        voice_combo = QComboBox()
        selected_voice_id = chat["voice_id"]

        def populate_persona_voices():
            language = language_combo.currentData()
            locale = next(
                (available for available in locales if available.name() == language),
                None,
            )
            if locale is None:
                return
            self.speech.setLocale(locale)
            voice_combo.clear()
            for voice in self.speech.availableVoices():
                voice_combo.addItem(voice.name(), self.voice_identifier(voice))
            voice_index = voice_combo.findData(selected_voice_id)
            if voice_index < 0:
                voice_index = voice_combo.findData(
                    self.voice_identifier(self.speech.voice())
                )
            if voice_index >= 0:
                voice_combo.setCurrentIndex(voice_index)

        populate_persona_voices()
        language_combo.currentIndexChanged.connect(populate_persona_voices)
        use_default.toggled.connect(language_combo.setDisabled)
        use_default.toggled.connect(voice_combo.setDisabled)
        language_combo.setDisabled(use_default.isChecked())
        voice_combo.setDisabled(use_default.isChecked())
        form.addRow(tr("Voz"), voice_combo)

        def preview_persona_voice():
            if use_default.isChecked():
                self.apply_voice_settings()
            else:
                selected_id = voice_combo.currentData() or ""
                language, _, voice_id = selected_id.partition("::")
                self.apply_voice_settings(
                    {
                        **self.voice_settings,
                        "language": language,
                        "voice_id": selected_id if voice_id else "",
                    }
                )
            self.speech.say("Olá! Esta é a voz desta persona.")

        preview_button = QPushButton(tr("Testar voz"))
        preview_button.clicked.connect(preview_persona_voice)
        form.addRow(preview_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primaryAction", True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            if use_default.isChecked():
                language, voice_id = "", ""
            else:
                selected_id = voice_combo.currentData() or ""
                language, separator, voice_name = selected_id.partition("::")
                if not separator or not voice_name:
                    QMessageBox.warning(
                        self,
                        tr("Voz inválida"),
                        tr("Escolha uma voz instalada ou use a voz padrão."),
                    )
                    self.apply_chat_voice_settings()
                    return
                voice_id = selected_id
            self.database.set_chat_voice(self.chat_id, language, voice_id)
            self.persona_voice_id = voice_id
            self.persona_voice_language = language
            self.update_persona_voice_button()

        self.stop_speech()
        self.apply_chat_voice_settings()

    def update_persona_voice_button(self):
        if self.persona_voice_id:
            voice_name = self.persona_voice_id.partition("::")[2]
            self.persona_voice_button.setText(f"Voz da persona: {voice_name}")
        else:
            self.persona_voice_button.setText(tr("Voz da persona: padrão"))

    def save_persona(self):
        if self.chat_id is None:
            return
        title = self.title_edit.text().strip() or tr("Novo chat")
        self.block_repetitive_thinking = (
            self.block_repetitive_thinking_checkbox.isChecked()
        )
        self.database.update_chat(
            self.chat_id,
            title,
            self.model_combo.currentText(),
            self.system_edit.toPlainText().strip(),
            self.temperature_edit.value(),
            self.icon_path,
            self.fast_mode,
            self.block_repetitive_thinking,
            self.is_favorite,
            self.persona_voice_language,
            self.persona_voice_id,
        )
        self.title_edit.setText(title)
        self.load_chats()

    def choose_icon(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Escolher ícone da IA"),
            "",
            tr("Avatares (*.png *.jpg *.jpeg *.bmp *.webp *.gif)"),
        )
        if path:
            self.change_chat_icon(path)

    def change_chat_icon(self, path: str):
        self.set_icon_path(path)
        if self.chat_id is not None:
            self.render_current_chat(keep_thinking_open=True)

    def set_icon_path(self, path: str):
        self.icon_path = path
        self.chat_avatar.hide()
        if self.avatar_movie is not None:
            self.avatar_movie.stop()
            self.avatar_movie.deleteLater()
            self.avatar_movie = None
        if self.animate_avatar.isChecked() and Path(path).suffix.lower() == ".gif":
            movie = QMovie(path, parent=self.icon_preview)
            if movie.isValid():
                movie.setScaledSize(self.chat_avatar.size())
                self.avatar_movie = movie
                self.icon_preview.setMovie(movie)
                self.chat_avatar.setMovie(movie)
                self.chat_avatar.show()
                movie.start()
                return
            movie.deleteLater()
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            self.icon_preview.clear()
            self.icon_preview.setText(tr("Sem ícone"))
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
            "Imagens (*.png *.jpg *.jpeg *.webp)",
        )
        self.add_message_images(paths)

    def add_message_images(self, paths: list[str]):
        for path in paths:
            reader = QImageReader(path)
            if not reader.canRead() or bytes(reader.format()).lower() not in {b"png", b"jpeg", b"webp"}:
                self.status_label.setText(f"Não foi possível abrir a imagem {Path(path).name}.")
                continue
            destination = self.attachments_dir / f"{uuid4().hex}_{Path(path).name}"
            try:
                self.attachments_dir.mkdir(parents=True, exist_ok=True)
                self.owned_pending_images.add(str(destination))
                shutil.copyfile(path, destination)
            except OSError as exc:
                self.discard_pending_file(str(destination))
                self.status_label.setText(f"Falha ao anexar {Path(path).name}.")
                self.status_label.setToolTip(str(exc))
                continue
            self.pending_images.append(str(destination))
        self.update_attachment_label()

    def add_clipboard_image(self, image: QImage):
        destination = self.attachments_dir / f"{uuid4().hex}_imagem-colada.png"
        try:
            self.attachments_dir.mkdir(parents=True, exist_ok=True)
            self.owned_pending_images.add(str(destination))
            if not image.save(str(destination), "PNG"):
                raise OSError("O formato da imagem não pôde ser salvo.")
        except OSError as exc:
            self.discard_pending_file(str(destination))
            self.status_label.setText(tr("Falha ao anexar a imagem da área de transferência."))
            self.status_label.setToolTip(str(exc))
            return
        self.pending_images.append(str(destination))
        self.update_attachment_label()

    def update_attachment_label(self):
        count = len(self.pending_images)
        text = {0: tr("Nenhuma imagem anexada"), 1: "1 imagem anexada"}.get(count, f"{count} imagens anexadas")
        self.attachment_label.setText(text)
        self.attachment_preview.set_paths(self.pending_images)
        self.fit_composer_height()

    def fit_composer_height(self):
        height = self.composer_height
        if self.pending_images:
            height = max(56, height - 20)
        self.input_edit.setFixedHeight(height)

    def discard_pending_file(self, path: str):
        if path not in self.owned_pending_images:
            return
        try:
            Path(path).unlink(missing_ok=True)
        except OSError as exc:
            self.status_label.setText(tr("Não foi possível excluir uma cópia temporária."))
            self.status_label.setToolTip(str(exc))
        else:
            self.owned_pending_images.remove(path)

    def remove_pending_image(self, path: str):
        if path in self.pending_images:
            self.pending_images.remove(path)
            self.discard_pending_file(path)
            self.update_attachment_label()

    def clear_pending_images(self):
        for path in self.owned_pending_images.copy():
            self.discard_pending_file(path)
        self.pending_images.clear()
        self.update_attachment_label()

    def export_current_chat(self):
        if self.chat_id is None:
            QMessageBox.information(self, tr("Exportar conversa"), tr("Selecione uma conversa."))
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
            tr("Exportar conversa"),
            f"{safe_title}.md",
            tr("Markdown (*.md);;Texto simples (*.txt)"),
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
            QMessageBox.warning(self, tr("Falha ao exportar"), str(exc))
            return
        self.status_label.setText(f"Conversa exportada: {path}")

    def export_full_backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Exportar backup completo"),
            "openpersona-backup.json",
            tr("Backup OPENpersona (*.json)"),
        )
        if not path:
            return
        if Path(path).suffix.lower() != ".json":
            path += ".json"
        try:
            backup = create_backup(self.database)
            payload = json.dumps(backup, ensure_ascii=False, indent=2).encode("utf-8")
            file = QSaveFile(path)
            if not file.open(QIODevice.OpenModeFlag.WriteOnly):
                raise OSError(file.errorString())
            if file.write(payload) != len(payload) or not file.commit():
                raise OSError(file.errorString())
        except (OSError, ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(
                self,
                tr("Falha ao exportar backup"),
                f"Não foi possível criar o backup: {exc}",
            )
            return
        self.status_label.setText(f"Backup exportado: {path}")

    def import_full_backup(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Importar backup completo"),
            "",
            tr("Backup OPENpersona (*.json)"),
        )
        if not path:
            return
        try:
            backup = json.loads(Path(path).read_text(encoding="utf-8"))
            imported_count = import_backup(
                self.database,
                backup,
                self.attachments_dir,
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
            sqlite3.Error,
        ) as exc:
            QMessageBox.warning(
                self,
                tr("Falha ao importar backup"),
                f"Não foi possível importar o backup: {exc}",
            )
            return
        self.chat_search.clear()
        self.load_chats()
        self.stop_speech()
        self.appearance_settings = self.database.get_appearance_settings()
        self.voice_settings = self.database.get_voice_settings()
        self.simple_mode = self.database.get_simple_mode()
        self.apply_appearance()
        self.apply_simple_mode()
        self.apply_chat_voice_settings()
        QMessageBox.information(
            self,
            tr("Backup importado"),
            f"{imported_count} conversa(s) importada(s)."
            + (" As personas e as preferências do backup foram restauradas." if "preferences" in backup else ""),
        )

    def copy_last_response(self):
        if self.chat_id is None:
            return
        messages = self.database.list_messages(self.chat_id)
        answer = next(
            (message["content"] for message in reversed(messages) if message["role"] == "assistant"),
            None,
        )
        if answer is None:
            QMessageBox.information(self, tr("Copiar resposta"), tr("Ainda não há resposta para copiar."))
            return
        QApplication.clipboard().setText(answer)
        self.status_label.setText(tr("Última resposta copiada."))

    def speak_last_response(self):
        if self.chat_id is None:
            QMessageBox.information(self, tr("Ouvir resposta"), tr("Selecione uma conversa."))
            return
        if self.speech is None:
            QMessageBox.warning(
                self,
                tr("Voz indisponível"),
                tr("Não há um mecanismo de voz instalado. Instale e configure "
                "o Speech Dispatcher com uma voz em português."),
            )
            return

        messages = self.database.list_messages(self.chat_id)
        answer = next(
            (
                message["content"]
                for message in reversed(messages)
                if message["role"] == "assistant" and message["content"].strip()
            ),
            None,
        )
        if answer is None:
            QMessageBox.information(
                self,
                tr("Ouvir resposta"),
                tr("Ainda não há uma resposta para ouvir."),
            )
            return

        self.apply_chat_voice_settings()
        self.speech.stop()
        self.speech.say(answer)

    def stop_speech(self):
        if self.speech is not None:
            self.speech.stop()

    def on_speech_state_changed(self, state):
        self.stop_speech_button.setEnabled(
            state
            in {
                QTextToSpeech.State.Speaking,
                QTextToSpeech.State.Synthesizing,
            }
        )
        self.stop_speech_button.setVisible(self.stop_speech_button.isEnabled())
        if state == QTextToSpeech.State.Error and self.speech is not None:
            QMessageBox.warning(
                self,
                tr("Falha na leitura"),
                f"Não foi possível reproduzir a resposta: "
                f"{self.speech.errorReason()}",
            )

    def speak_text(self, text: str):
        if self.speech is None or not text.strip():
            return
        self.apply_chat_voice_settings()
        self.speech.stop()
        self.speech.say(text)

    def regenerate_response(self):
        if self.chat_id is None or self.worker_thread is not None:
            return
        messages = self.database.list_context_messages(self.chat_id)
        preceding = messages
        replacing_id = None
        if messages and messages[-1]["role"] == "assistant":
            preceding = messages[:-1]
            replacing_id = messages[-1]["id"]
        if not preceding or preceding[-1]["role"] != "user":
            QMessageBox.information(
                self,
                tr("Regenerar resposta"),
                tr("Não há uma mensagem recente do usuário para responder novamente."),
            )
            return
        self.request_response(regenerating_message_id=replacing_id)

    def hide_current_chat(self):
        if self.chat_id is None:
            return
        if self.chat_id == self.generating_chat_id:
            self.status_label.setText(tr("Pare a geração antes de ocultar esta conversa."))
            return
        if self.pending_images:
            self.status_label.setText(tr("Envie ou remova os anexos antes de ocultar esta conversa."))
            return
        self.save_current_draft()
        self.database.set_chat_hidden(self.chat_id, True)
        self.clear_active_chat()
        self.status_label.setText(tr("Conversa ocultada. Você pode restaurá-la em Conversas ocultas."))

    def open_hidden_chats(self):
        dialog = ThemedDialog(self)
        dialog.setWindowTitle(tr("Conversas ocultas"))
        dialog.resize(380, 260)
        layout = QVBoxLayout(dialog)
        chats = self.database.list_chats(hidden=True)
        buttons = QDialogButtonBox()
        buttons.addButton(tr("Fechar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(dialog.reject)
        if chats:
            chat_list = QListWidget()
            chat_list.setAccessibleName(tr("Conversas ocultas"))
            for chat in chats:
                item = QListWidgetItem(chat["title"], chat_list)
                item.setData(Qt.ItemDataRole.UserRole, chat["id"])
            chat_list.setCurrentRow(0)
            layout.addWidget(chat_list)
            restore = buttons.addButton(tr("Restaurar conversa"), QDialogButtonBox.ButtonRole.AcceptRole)
            restore.setProperty("primaryAction", True)
            buttons.accepted.connect(dialog.accept)
        else:
            layout.addWidget(QLabel(tr("Nenhuma conversa oculta.")), 1)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted and chats:
            chat_id = chat_list.currentItem().data(Qt.ItemDataRole.UserRole)
            self.database.set_chat_hidden(chat_id, False)
            self.load_chats()
            self.status_label.setText(tr("Conversa restaurada."))
        dialog.deleteLater()

    def reset_persona_context(self):
        chat_id = self.chat_id
        if chat_id is None or self.pending_context_reset is not None:
            return
        linked_persona = self.database.connection.execute(
            "SELECT 1 FROM chat_personas WHERE chat_id = ?", (chat_id,),
        ).fetchone()
        clear_memory = confirm_context_reset(self, bool(linked_persona))
        if clear_memory is None:
            return
        if self.worker is not None:
            self.pending_context_reset = (chat_id, clear_memory)
            self.abort_button.setEnabled(False)
            self.status_label.setText(tr("Interrompendo a geração para reiniciar o contexto…"))
            self.worker.cancel("context_reset")
            return
        self.apply_context_reset(chat_id, clear_memory)

    def apply_context_reset(self, chat_id, clear_memory):
        try:
            if not self.database.reset_chat_context(chat_id, clear_memory=clear_memory):
                return
        except sqlite3.Error:
            self.status_label.setText(tr("Não foi possível reiniciar o contexto."))
            return
        if self.chat_id == chat_id:
            self.render_current_chat()
            self.messages_edit.moveCursor(QTextCursor.MoveOperation.End)
            self.refresh_continue_button()
        self.load_chats()
        self.status_label.setText(tr("Contexto da persona reiniciado."))

    def delete_chat_message(self, chat_id, message_id):
        if self.worker_thread is not None or self.pending_context_reset is not None:
            self.status_label.setText(tr("Aguarde ou pare a geração antes de excluir mensagens."))
            return
        scope = confirm_message_deletion(self)
        if scope is None or self.worker_thread is not None:
            return
        try:
            removed = self.database.delete_messages(chat_id, message_id, scope)
        except sqlite3.Error:
            self.status_label.setText(tr("Não foi possível excluir as mensagens."))
            return
        if removed is None:
            return
        remove_unreferenced_images(self.database, self.attachments_dir, removed, self.pending_images)
        if self.chat_id == chat_id:
            self.stop_speech()
            self.render_current_chat()
            self.reset_message_search(self.message_search_edit.text())
            self.refresh_continue_button()
            self.populate_pins()
        self.load_chats()
        self.status_label.setText(tr("Mensagens excluídas da conversa."))

    def delete_chat(self):
        if self.chat_id is None:
            return
        if self.chat_id == self.generating_chat_id:
            self.status_label.setText(tr("Pare a geração antes de excluir esta conversa."))
            return
        answer = QMessageBox.question(
            self,
            tr("Excluir chat"),
            tr("Deseja excluir este chat e suas mensagens?"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.draft_timer.stop()
        self.database.delete_chat(self.chat_id)
        self.clear_active_chat()

    def clear_active_chat(self):
        self.stop_speech()
        self.chat_id = None
        self.input_edit.clear()
        self.clear_pending_images()
        self.messages_edit.clear()
        self.title_edit.clear()
        self.system_edit.clear()
        self.show_saved_thinking("")
        self.set_icon_path("")
        self.is_favorite = False
        self.favorite_chat_button.setChecked(False)
        self.favorite_chat_button.setText(tr("☆ Favoritar conversa"))
        self.refresh_continue_button()
        self.load_chats()

    def append_message(
        self,
        role: str,
        content: str,
        image_paths: list[str] | None = None,
        interrupted: bool = False,
        *,
        message_id: int | None = None,
        can_regenerate: bool = False,
        in_context: bool = True,
    ):
        start = self.messages_edit.document().characterCount() - 1
        label = tr("Você") if role == "user" else tr("IA")
        if role == "assistant" and interrupted:
            label = tr("IA (geração interrompida)")
        avatar = self.response_avatar_html if role == "assistant" else ""
        self.messages_edit.append(f"{avatar}<b>{label}:</b>")
        if message_id is not None:
            self.message_positions[message_id] = self.messages_edit.document().lastBlock().position()
        if role == "assistant" and content:
            markdown = QTextDocument()
            markdown.setMarkdown(content, MARKDOWN_FEATURES)
            first_block_format = markdown.begin().blockFormat()
            first_block_format.clearProperty(QTextFormat.Property.ObjectIndex)
            cursor = QTextCursor(self.messages_edit.document())
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertBlock(first_block_format, QTextCharFormat())
            cursor.insertFragment(QTextDocumentFragment(markdown))
        else:
            self.messages_edit.append(html.escape(content).replace("\n", "<br>"))
        for path in image_paths or []:
            self.messages_edit.append(
                f"<i>[Imagem anexada: {html.escape(attachment_display_name(path))}]</i>"
            )
        if role == "user" and message_id is not None:
            actions = [("edit-question", tr("Editar e reenviar"))] if in_context else []
            actions.append(("delete-message", tr("Excluir mensagem")))
            self.append_message_actions(actions, message_id)
        if role == "assistant" and message_id is not None:
            actions = []
            if content:
                actions.extend((("copy", tr("Copiar")), ("speak", tr("Ouvir"))))
                if self.code_from_markdown(markdown):
                    actions.append(("code", tr("Copiar código")))
            if can_regenerate:
                if interrupted:
                    actions.append(("continue", tr("Continuar")))
                actions.append(("regenerate", tr("Regenerar resposta")))
            actions.append(("delete-message", tr("Excluir mensagem")))
            self.append_message_actions(actions, message_id)
            if content.strip() and not interrupted:
                self.append_message_actions([("follow-up", tr("Pedir à IA ▾" if in_context else "Ações ▾"))], message_id)
        self.messages_edit.append("")
        if role == "assistant":
            self.messages_edit.color_links(start)

    def append_message_actions(self, actions: list[tuple[str, str]], message_id: int):
        self.messages_edit.append(" &nbsp; ".join(
            f'<a href="chat-action://{self.message_action_token}/{action}/{message_id}">{label}</a>'
            for action, label in actions
        ))

    @staticmethod
    def code_from_markdown(document: QTextDocument) -> str:
        lines = []
        block = document.begin()
        while block.isValid():
            if block.blockFormat().hasProperty(QTextFormat.Property.BlockCodeFence):
                lines.append(block.text())
            elif lines and lines[-1] != "":
                lines.append("")
            block = block.next()
        return "\n".join(lines).rstrip("\n")

    def populate_pins(self):
        self.pins_menu.clear()
        for message in self.database.list_messages(self.chat_id):
            if not message["pinned"]:
                continue
            preview = " ".join(message["content"].split())
            if len(preview) > 64:
                preview = preview[:63] + "…"
            note = message["pin_note"]
            if note:
                summary = " ".join(note.split())
                if len(summary) > 44:
                    summary = summary[:43] + "…"
                preview += " · " + tr("Nota: {note}").format(note=summary)
            action = self.pins_menu.addAction(preview.replace("&", "&&"))
            action.triggered.connect(
                lambda checked=False, mid=message["id"]: self.jump_to_message(mid)
            )
        if self.pins_menu.isEmpty():
            self.pins_menu.addAction(tr("Nenhuma resposta fixada neste chat.")).setEnabled(False)

    def jump_to_message(self, message_id):
        position = self.message_positions.get(message_id)
        if position is None:
            return
        cursor = self.messages_edit.textCursor()
        cursor.setPosition(position)
        self.messages_edit.setTextCursor(cursor)
        bar = self.messages_edit.verticalScrollBar()
        bar.setValue(bar.value() + self.messages_edit.cursorRect().top())

    def handle_message_action(self, url: QUrl):
        if url.scheme() != "chat-action" or url.host() != self.message_action_token:
            return
        action, _, message_id = url.path().lstrip("/").partition("/")
        if not message_id.isascii() or not message_id.isdigit() or self.chat_id is None:
            return
        messages = self.database.list_messages(self.chat_id)
        message = next((row for row in messages if str(row["id"]) == message_id), None)
        if message is None or message["role"] not in ("user", "assistant"):
            return
        if action == "delete-message":
            self.delete_chat_message(self.chat_id, message["id"])
            return
        in_context = message["id"] > self.database.context_cutoff(self.chat_id)
        if not in_context and action in {"edit-question", "study", "branch", "regenerate", "continue", *FOLLOW_UPS}:
            return
        if message["role"] == "user" and action == "edit-question":
            if self.worker_thread is None:
                question, ok = QInputDialog.getMultiLineText(
                    self, tr("Editar e reenviar"), tr("Mensagem"), message["content"],
                )
                if ok and question.strip() and self.branch_from_response(message["id"], edited_question=question.strip()):
                    self.request_response()
            return
        if message["role"] != "assistant":
            return
        if action == "follow-up":
            if message["interrupted"] or not message["content"].strip():
                return
            menu = QMenu(self.messages_edit)
            actions = {}
            if message["id"] == messages[-1]["id"]:
                for key, (label, _) in FOLLOW_UPS.items():
                    actions[menu.addAction(tr(label))] = key
                menu.addSeparator()
            label = tr("Desafixar resposta") if message["pinned"] else tr("Fixar resposta")
            actions[menu.addAction(label)] = "toggle-pin"
            if message["pinned"]:
                label = tr("Editar nota") if message["pin_note"] else tr("Adicionar nota")
                actions[menu.addAction(label)] = "pin-note"
            if in_context:
                actions[menu.addAction(tr("Estudar esta resposta"))] = "study"
                actions[menu.addAction(tr("Criar ramificação"))] = "branch"
            chosen = menu.exec(QCursor.pos())
            menu.deleteLater()
            if chosen in actions:
                self.handle_message_action(
                    QUrl(f"chat-action://{self.message_action_token}/{actions[chosen]}/{message_id}")
                )
            return
        if action == "study":
            if not message["interrupted"] and message["content"].strip():
                self.open_model_activity(True, source=message["content"])
            return
        if action == "pin-note":
            if message["pinned"]:
                note, accepted = QInputDialog.getMultiLineText(
                    self, tr("Nota da resposta fixada"), tr("Por que esta resposta é útil?"),
                    message["pin_note"],
                )
                if accepted:
                    self.database.set_pin_note(self.chat_id, message["id"], note.strip())
            return
        if action == "toggle-pin":
            if not message["interrupted"] and message["content"].strip():
                pinned = not message["pinned"]
                self.database.set_pinned(self.chat_id, message["id"], pinned)
                self.status_label.setText(tr("Resposta fixada.") if pinned else tr("Resposta desafixada."))
            return
        if action == "branch":
            if message["content"].strip() and not message["interrupted"]:
                self.branch_from_response(message["id"])
            return
        if action in FOLLOW_UPS:
            if (
                self.worker_thread is None
                and message["id"] == messages[-1]["id"]
                and message["content"].strip()
                and not message["interrupted"]
            ):
                _, prompt = FOLLOW_UPS[action]
                self.input_edit.moveCursor(QTextCursor.MoveOperation.End)
                draft = self.input_edit.toPlainText()
                if prompt not in draft.splitlines():
                    self.input_edit.insertPlainText(("\n\n" if draft.strip() else "") + prompt)
                self.input_edit.setFocus()
            return
        if action == "regenerate" and message["id"] == messages[-1]["id"]:
            self.regenerate_response()
        elif action == "continue" and message["id"] == messages[-1]["id"]:
            self.continue_response()
        elif action == "speak":
            if self.speech is None:
                self.status_label.setText(tr("Nenhum mecanismo de voz está disponível. Confira Configurar voz."))
            else:
                self.speak_text(message["content"])
        elif action == "copy":
            QApplication.clipboard().setText(message["content"])
            self.status_label.setText(tr("Resposta copiada."))
        elif action == "code":
            document = QTextDocument()
            document.setMarkdown(message["content"], MARKDOWN_FEATURES)
            QApplication.clipboard().setText(self.code_from_markdown(document))
            self.status_label.setText(tr("Código copiado."))

    def branch_from_response(self, message_id: int, *, edited_question=None):
        if self.chat_id is None:
            return
        if message_id <= self.database.context_cutoff(self.chat_id):
            return
        if self.worker_thread is not None:
            self.status_label.setText(tr("Aguarde ou pare a geração antes de criar uma ramificação."))
            return
        if self.input_edit.toPlainText().strip() or self.pending_images:
            self.status_label.setText(tr("Envie ou limpe o rascunho e os anexos antes de criar uma ramificação."))
            return

        source = self.database.get_chat(self.chat_id)
        if source is None:
            return
        title = tr("Ramificação de: {title}").format(title=source["title"])
        try:
            branch_id = self.database.branch_chat(source["id"], message_id, title, edited_question=edited_question)
        except sqlite3.Error:
            self.status_label.setText(tr("Não foi possível criar a ramificação."))
            return
        if branch_id is None:
            return
        self.tag_filter.setCurrentIndex(0)
        self.chat_search.clear()
        self.switch_chat_draft(branch_id)
        self.load_chats()
        self.open_chat(self.chat_list.currentItem())
        if source["model"] in self.installed_models:
            self.status_label.setText(tr("Ramificação criada."))
        self.input_edit.setFocus()
        return True

    def send_message(self):
        if self.chat_id is None:
            QMessageBox.information(self, tr("Chat"), tr("Crie um chat antes de enviar uma mensagem."))
            return
        if self.worker_thread is not None or (self.mobile and (self.mobile.game_busy or self.mobile.reserved(self.chat_id))):
            return

        content = self.input_edit.toPlainText().strip()
        model = self.model_combo.currentText()
        if (not content and not self.pending_images) or not model:
            return

        image_paths = self.pending_images.copy()
        self.database.add_message(self.chat_id, "user", content, image_paths)
        self.owned_pending_images.difference_update(image_paths)
        self.render_current_chat()
        self.input_edit.clear()
        self.save_current_draft()
        self.clear_pending_images()
        self.request_response()

    def continue_response(self):
        if self.chat_id is None or self.worker_thread is not None:
            return
        messages = self.database.list_context_messages(self.chat_id)
        if (
            not messages
            or messages[-1]["role"] != "assistant"
            or not messages[-1]["interrupted"]
        ):
            self.status_label.setText(tr("Não há resposta interrompida para continuar."))
            self.refresh_continue_button()
            return
        self.request_response(continuing_message_id=messages[-1]["id"])

    def request_response(
        self,
        continuing_message_id: int | None = None,
        *,
        regenerating_message_id: int | None = None,
        remote_chat_id: int | None = None,
    ):
        remote = remote_chat_id is not None
        chat_id = remote_chat_id if remote else self.chat_id
        if chat_id is None or self.worker_thread is not None or (self.mobile and self.mobile.game_busy):
            return False
        chat = self.database.get_chat(chat_id)
        if chat is None:
            return False
        model = chat["model"] if remote else self.model_combo.currentText()
        if not model:
            return False
        messages = []
        persona_prompt = (chat["system_prompt"] if remote else self.system_edit.toPlainText()).strip()
        system_prompt = DEFAULT_RESPONSE_INSTRUCTION
        if persona_prompt:
            system_prompt += f"\n\nInstruções da persona:\n{persona_prompt}"
        memory = self.database.connection.execute(
            "SELECT body FROM persona_memory JOIN chat_personas USING(persona_id) WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()
        if memory:
            system_prompt += "\n\nMemória fornecida pelo usuário para esta persona:\n" + memory["body"]
        messages.append({"role": "system", "content": system_prompt})
        try:
            stored_messages = self.database.list_context_messages(chat_id)
            previous_answer = ""
            for message in stored_messages:
                if message["id"] == regenerating_message_id:
                    continue
                if message["role"] == "assistant" and not message["content"].strip():
                    continue
                if message["id"] == continuing_message_id:
                    previous_answer = message["content"]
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
            if previous_answer:
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Continue sua resposta anterior exatamente de onde parou. "
                            "Não repita o conteúdo que já escreveu."
                        ),
                    }
                )
        except (OSError, ValueError) as exc:
            if not remote:
                QMessageBox.warning(
                    self,
                    tr("Falha ao carregar imagem"),
                    f"Não foi possível preparar uma imagem do histórico: {exc}",
                )
            return False

        self.remote_generation = remote
        self.continuing_message_id = continuing_message_id
        self.regenerating_message_id = regenerating_message_id
        self.generation_revision = chat["history_revision"]
        selected_limits = self.generation_limits(model)
        limits = dict(zip(("context_tokens", "reply_tokens"), selected_limits)) if selected_limits else None
        self.generation_vram_peak = None
        self.pending_generation_metrics = None
        if is_windows():
            from chat_local.windows_vram import WindowsVramQuery

            try:
                self.windows_vram = WindowsVramQuery()
            except (OSError, AttributeError):
                self.windows_vram = None
        if self.windows_vram is not None or sys.platform.startswith("linux"):
            self.sample_generation_vram()
            self.vram_sampler.start()
        self.worker_thread = QThread()
        self.worker = ChatWorker(
            self.ollama,
            model,
            messages,
            chat["temperature"] if remote else self.temperature_edit.value(),
            bool(chat["fast_mode"]) if remote else self.fast_mode,
            bool(chat["block_repetitive_thinking"]) if remote else self.block_repetitive_thinking,
            token_limits=limits, previous_answer=previous_answer,
        )
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.started.connect(self.worker.run)
        self.guardian_notice = ""
        self.worker.guardian_result.connect(self.record_chat_guardian_result)
        self.worker.guardian_blocked.connect(self.finish_guardian_blocked)
        self.worker.generation_metrics.connect(self.record_generation_metrics)
        self.worker.retrying_without_thinking.connect(self.show_thinking_retry)
        self.worker.finished.connect(self.finish_response)
        self.worker.cancelled.connect(self.finish_cancelled)
        self.worker.failed.connect(self.fail_response)
        if chat_id == self.chat_id:
            label = tr("IA")
            if continuing_message_id is not None:
                label = "IA (continuação)"
            elif regenerating_message_id is not None:
                label = "IA (nova tentativa)"
            self.messages_edit.append(f"<b>{label}:</b>")
            self.thinking_edit.clear()
            self.thinking_toggle.setChecked(False)
            self.thinking_toggle.setEnabled(False)
            self.thinking_toggle.setText(tr("Validação pelo Guardian ao concluir"))
            self.status_label.setText(tr("Aguardando resposta do modelo..."))
            self.status_label.setToolTip("")
        self.send_button.setEnabled(False)
        self.abort_button.setEnabled(True)
        self.abort_button.show()
        self.generating_chat_id = chat_id
        self.refresh_continue_button()
        self.mascot.state("thinking")
        self.worker_thread.start()
        return True

    def abort_generation(self):
        if self.worker is None:
            return
        self.abort_button.setEnabled(False)
        self.status_label.setText(tr("Interrompendo a geração..."))
        self.worker.cancel()

    def record_chat_guardian_result(self, disposition):
        self.guardian_event.emit(disposition)
        self.guardian_notice = {"corrected": NOTICE, "local": LOCAL_NOTICE}.get(disposition, "")

    def finish_guardian_blocked(self):
        if self.remote_generation and self.mobile:
            self.mobile.outcome("blocked")
        self.mascot.state("idle")
        if self.chat_id == self.generating_chat_id and self.chat_id is not None:
            self.render_current_chat()
            self.status_label.setText(tr(FALLBACK))
        self.cleanup_worker()

    def show_thinking_retry(self, reason: str):
        if self.generating_chat_id != self.chat_id:
            return
        self.thinking_edit.clear()
        self.thinking_toggle.setChecked(False)
        self.thinking_toggle.setText(tr("Nova tentativa"))
        status = {
            "repetition": "O pensamento entrou em repetição.",
            "thinking_limit": "O pensamento atingiu o limite.",
            "no_answer": "O pensamento terminou sem resposta.",
        }
        self.status_label.setText(f"{status[reason]} Tentando uma resposta direta…")

    def save_response(
        self,
        chat_id: int,
        answer: str,
        thinking: str,
        interrupted: bool,
    ) -> str | None:
        if self.regenerating_message_id is not None:
            if answer.strip() and not interrupted:
                updated = self.database.update_message(
                    self.regenerating_message_id, answer, thinking, interrupted=False,
                    expected_revision=self.generation_revision,
                )
                if not updated:
                    return None
            return answer
        if self.continuing_message_id is None:
            if answer or thinking:
                saved = self.database.add_message(
                    chat_id,
                    "assistant",
                    answer,
                    thinking=thinking,
                    interrupted=interrupted,
                    expected_revision=self.generation_revision,
                )
                if saved is None:
                    return None
            return answer

        message = next(
            (
                message
                for message in self.database.list_messages(chat_id)
                if message["id"] == self.continuing_message_id
            ),
            None,
        )
        if message is None:
            return None
        previous_answer = message["content"]
        separator = (
            "\n"
            if previous_answer
            and answer
            and not previous_answer.endswith(("\n", " "))
            and not answer.startswith((" ", "\n"))
            else ""
        )
        combined_answer = previous_answer + separator + answer
        previous_thinking = message["thinking"]
        combined_thinking = previous_thinking
        if thinking:
            if combined_thinking and not combined_thinking.endswith("\n"):
                combined_thinking += "\n"
            combined_thinking += thinking
        updated = self.database.update_message(
            self.continuing_message_id,
            combined_answer,
            combined_thinking,
            interrupted,
            expected_revision=self.generation_revision,
        )
        return combined_answer if updated else None

    def finish_response(self, answer: str, thinking: str):
        chat_id = self.generating_chat_id
        continuing = self.continuing_message_id is not None
        has_answer = bool(answer.strip())
        self.mascot.state("celebrate" if has_answer else "tilt")
        if has_answer and supports_desktop_tools() and self.pending_generation_metrics is not None:
            model, latency, rate, _ = self.pending_generation_metrics
            self.sample_generation_vram()
            self.database.record_performance(model, latency, rate if rate >= 0 else None, self.generation_vram_peak)
        complete_answer = answer
        if chat_id is not None and (answer or thinking or continuing):
            complete_answer = self.save_response(
                chat_id,
                answer,
                thinking,
                interrupted=not has_answer,
            )
            self.status_label.setText("")
        if chat_id == self.chat_id and chat_id is not None:
            self.thinking_toggle.setChecked(bool(thinking))
            self.render_current_chat(keep_thinking_open=True)
            if self.guardian_notice:
                self.status_label.setText(tr(self.guardian_notice))
        if complete_answer is None:
            self.status_label.setText(tr("A conversa mudou durante a geração. A resposta foi descartada."))
            if self.remote_generation and self.mobile:
                self.mobile.outcome("stale")
            self.cleanup_worker()
            return
        if (
            has_answer
            and chat_id == self.chat_id
            and self.voice_settings["auto_read"] == "1"
        ):
            self.speak_text(complete_answer)
        if not has_answer and self.pending_context_reset is None:
            self.status_label.setText(tr("O modelo terminou sem retornar texto."))
            if thinking:
                details = (
                    "O modelo mostrou o pensamento, mas não produziu a resposta final. "
                    "Você pode ativar Resposta direta e clicar em Regenerar resposta."
                )
            else:
                details = "O modelo nao retornou texto."
            if not self.remote_generation:
                QMessageBox.warning(self, tr("Resposta vazia"), details)
        if self.remote_generation and self.mobile:
            self.mobile.outcome("ready" if has_answer else "failed")
        self.cleanup_worker()

    def save_interrupted_response(self, answer: str, thinking: str) -> bool:
        chat_id = self.generating_chat_id
        continuing = self.continuing_message_id is not None
        saved_partial = (
            chat_id is not None
            and self.regenerating_message_id is None
            and bool(answer.strip() or thinking.strip())
        )
        if chat_id is not None and (saved_partial or continuing):
            stored = self.save_response(chat_id, answer, thinking, interrupted=True)
            saved_partial = saved_partial and stored is not None
        if chat_id == self.chat_id and chat_id is not None:
            self.render_current_chat(keep_thinking_open=True)
        return saved_partial

    def finish_cancelled(self, answer: str, thinking: str, reason: str):
        self.mascot.state("idle")
        self.save_interrupted_response(answer, thinking)
        if self.remote_generation and self.mobile:
            self.mobile.outcome("cancelled")
        status = {
            "repetition": "A geração parou porque o pensamento entrou em repetição.",
            "thinking_limit": "A geração parou porque o pensamento atingiu o limite.",
            "no_answer": "O modelo terminou sem responder. Você pode regenerar ou escolher outro modelo.",
        }
        self.status_label.setText(status.get(reason, tr("Geração interrompida.")))
        self.cleanup_worker()

    def fail_response(self, message: str, answer: str, thinking: str):
        self.mascot.state("tilt")
        saved_partial = self.save_interrupted_response(answer, thinking)
        resetting = self.pending_context_reset is not None
        remote = self.remote_generation
        if remote and self.mobile:
            self.mobile.outcome("failed")
        self.cleanup_worker()
        if resetting:
            return
        if saved_partial:
            self.status_label.setText(
                tr("A geração falhou. O trecho recebido foi salvo e pode ser retomado.")
            )
            self.status_label.setToolTip(message)
        else:
            self.status_label.setText(tr("Falha ao gerar resposta."))
            if not remote:
                QMessageBox.warning(self, tr("Erro"), message)

    def cleanup_worker(self):
        self.vram_sampler.stop()
        if self.windows_vram is not None:
            self.windows_vram.close()
            self.windows_vram = None
        if self.worker_thread is not None:
            self.worker_thread.quit()
            self.worker_thread.wait()
        self.worker_thread = None
        self.worker = None
        self.remote_generation = False
        self.generating_chat_id = None
        self.generation_revision = None
        self.continuing_message_id = None
        self.regenerating_message_id = None
        self.send_button.setEnabled(True)
        self.abort_button.setEnabled(False)
        self.abort_button.hide()
        self.refresh_continue_button()
        pending, self.pending_context_reset = self.pending_context_reset, None
        if pending is not None:
            self.apply_context_reset(*pending)
            if self.close_after_context_reset:
                self.close_after_context_reset = False
                QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self.pending_context_reset is not None:
            self.close_after_context_reset = True
            event.ignore()
            return
        if self.mobile:
            self.mobile.stop()
        self.stop_speech()
        self.cleanup_worker()
        self.mascot.release()
        self.clear_pending_images()
        self.save_current_draft()
        self.database.close()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description="OPENpersona.ia")
    parser.add_argument(
        "--chat-id",
        type=int,
        help="Abrir diretamente uma conversa existente.",
    )
    args, qt_args = parser.parse_known_args()

    app = QApplication([sys.argv[0], *qt_args])
    if is_windows():
        app.setWindowIcon(QIcon(str(windows_app_icon())))
    configure_language(app, saved_language())
    window = MainWindow(initial_chat_id=args.chat_id, show_startup=True)
    window.show()
    if window.startup_splash is not None:
        window.startup_splash.finish(window)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
