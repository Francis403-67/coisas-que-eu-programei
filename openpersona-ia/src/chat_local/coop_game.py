from dataclasses import dataclass
from itertools import product
from random import Random, random, randrange, sample, shuffle

from PySide6.QtCore import QSize, Qt, QThread
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QInputDialog, QMenu, QMessageBox, QPushButton, QWidget,
    QTextEdit, QVBoxLayout,
)

from chat_local.game_style import difficulty_selector, door_icon, style_game
from chat_local.guardian import FALLBACK, NOTICE, guarded_reply
from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


@dataclass(frozen=True)
class Sector:
    name: str
    shapes: tuple[str, ...]
    colors: tuple[str, ...]
    reported_color_index: int = 0

    @property
    def shape(self) -> str:
        return self.shapes[0]

    @property
    def color(self) -> str:
        return self.colors[0]

    @property
    def reported_color(self) -> str:
        return self.colors[self.reported_color_index]

    @property
    def copilot_lies(self) -> bool:
        return self.reported_color_index != 0

    def doors(self) -> list[tuple[str, str]]:
        doors = list(product(self.shapes, self.colors))
        shuffle(doors)
        return doors


SECTOR_NAMES = ("Observatório", "Jardim lunar", "Hangar")
LIE_CHANCES = {"easy": 0, "normal": 0.25, "hard": 0.50}
OPTIONS_PER_AXIS = {"easy": 2, "normal": 3, "hard": 4}
DOOR_SYMBOLS = {
    "Círculo": "●",
    "Triângulo": "▲",
    "Estrela": "★",
    "Quadrado": "■",
    "Losango": "◆",
    "Lua crescente": "☾",
    "Coração": "♥",
    "Hexágono": "⬢",
    "Cruz": "✚",
    "Raio": "ϟ",
    "Seta": "➜",
    "Flor": "✿",
}
DOOR_COLORS = {
    "Azul": "#75bbff",
    "Verde": "#61e5aa",
    "Roxo": "#ce9aff",
    "Amarelo": "#ffdf63",
    "Laranja": "#ffa460",
    "Rosa": "#ff87aa",
    "Branco": "#f4f7ff",
    "Vermelho": "#ff6861",
    "Ciano": "#55e8ff",
    "Marrom": "#bd9473",
    "Magenta": "#f86ae5",
    "Cinza": "#9ea9bb",
}


def new_sectors(difficulty: str = "normal") -> tuple[Sector, ...]:
    # Each symbol and color appears in at most one sector per game.
    count = OPTIONS_PER_AXIS[difficulty]
    total = count * len(SECTOR_NAMES)
    shapes = sample(tuple(DOOR_SYMBOLS), total)
    colors = sample(tuple(DOOR_COLORS), total)
    return tuple(
        Sector(
            name,
            tuple(shapes[start:start + count]),
            tuple(colors[start:start + count]),
            reported_color_index=randrange(1, count) if random() < LIE_CHANCES[difficulty] else 0,
        )
        for start, name in zip(range(0, total, count), SECTOR_NAMES)
    )


def challenge_code(sectors, *, detective=False):
    shapes, colors = tuple(DOOR_SYMBOLS), tuple(DOOR_COLORS)
    parts = []
    for sector in sectors:
        parts.append("".join(format(shapes.index(shape), "x") for shape in sector.shapes)
                     + "".join(format(colors.index(color), "x") for color in sector.colors)
                     + str(sector.reported_color_index))
    return ("ED2-" if detective else "ED1-") + "-".join(parts)


def decode_challenge(code):
    prefix, *parts = code.strip().lower().split("-")
    if prefix not in {"ed1", "ed2"} or len(parts) != len(SECTOR_NAMES):
        raise ValueError
    size = (len(parts[0]) - 1) // 2
    if size not in OPTIONS_PER_AXIS.values():
        raise ValueError
    sectors = []
    for name, part in zip(SECTOR_NAMES, parts):
        if len(part) != 2 * size + 1 or any(c not in "0123456789abcdef" for c in part):
            raise ValueError
        numbers = [int(c, 16) for c in part]
        shapes = tuple(tuple(DOOR_SYMBOLS)[i] for i in numbers[:size])
        colors = tuple(tuple(DOOR_COLORS)[i] for i in numbers[size:-1])
        if len(set(shapes)) != size or len(set(colors)) != size or numbers[-1] >= size:
            raise ValueError
        sectors.append(Sector(name, shapes, colors, numbers[-1]))
    return tuple(sectors)


class ScoutRequest(QThread):
    def __init__(
        self, parent, client: OllamaClient, model: str, color: str, history: list[dict],
        *, detective: bool = False, symbol: str | None = None,
    ):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.color = color
        self.history = history
        self.detective = detective
        self.symbol = symbol
        self.reply = ""
        self.corrected = False
        self.error = ""

    def guardian_result(self, disposition):
        self.corrected = disposition == "corrected"

    def run(self):
        instruction = tr(
            "Você é o copiloto da Estação em Dupla. Seu sensor mostra a cor {color}. "
            "Diga essa cor ao jogador e responda à pergunta em até três frases. "
            "O jogador tem a pista do símbolo no mapa. Você não conhece o símbolo. "
            "Responda em português."
        ).format(color=tr(self.color))
        if self.detective:
            if self.symbol is None:
                instruction += " " + tr("Pergunte qual símbolo aparece no mapa do jogador.")
            else:
                instruction += " " + tr(
                    "O jogador compartilhou o símbolo {symbol}. Diga que ele deve combinar esse símbolo com a cor."
                ).format(symbol=tr(self.symbol))
        messages = [{"role": "system", "content": instruction}, *self.history]
        try:
            self.reply = guarded_reply(
                self.client, self.model, messages, 0.2, think=False, timeout=30,
                on_result=self.guardian_result,
            )
            if self.reply is None:
                self.error = tr(FALLBACK)
            elif not self.reply:
                self.error = tr("O copiloto voltou sem resposta. Tente consultar de novo.")
        except OllamaError as exc:
            self.error = tr(str(exc))
        except (OSError, ValueError, TypeError, AttributeError):
            self.error = tr("Não foi possível ler a resposta do copiloto. Tente novamente.")


class CoopGameDialog(QDialog):
    def __init__(self, parent, client: OllamaClient, model: str):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.round_index = 0
        self.history: list[dict] = []
        self.request = None
        self.has_hint = False
        self.detective = False
        self.symbol_shared = False
        self.setWindowTitle(tr("Estação em Dupla"))
        self.resize(600, 465)

        layout = QVBoxLayout(self)
        style_game(self, layout, "✦", "#101b30", "#1c2c47", "#edf6ff", "#68e1da", "#102238", "#607998")
        self.heading = QLabel()
        heading_font = self.heading.font()
        heading_font.setPointSize(15)
        heading_font.setBold(True)
        self.heading.setFont(heading_font)
        layout.addWidget(self.heading)
        self.map_clue = QLabel()
        self.map_clue.setWordWrap(True)
        layout.addWidget(self.map_clue)
        self.rules = QLabel()
        self.rules.setWordWrap(True)
        layout.addWidget(self.rules)

        self.radio = QTextEdit()
        self.radio.setReadOnly(True)
        self.radio.setAccessibleName(tr("Conversa com o copiloto"))
        layout.addWidget(self.radio, 1)
        row = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setAccessibleName(tr("Mensagem para o copiloto"))
        self.question.setPlaceholderText(tr("Ex.: Meu mapa mostra um círculo. Qual cor você vê?"))
        self.question.setMaxLength(300)
        self.question.returnPressed.connect(self.ask_scout)
        row.addWidget(self.question, 1)
        self.ask = QPushButton(tr("Consultar copiloto"))
        self.ask.setObjectName("primary")
        self.ask.clicked.connect(self.ask_scout)
        row.addWidget(self.ask)
        layout.addLayout(row)
        self.previous_color = QComboBox()
        self.previous_color.setAccessibleName(tr("Cor da porta do setor anterior"))
        layout.addWidget(self.previous_color)
        self.symbol_exchange = QWidget()
        exchange_row = QHBoxLayout(self.symbol_exchange)
        exchange_row.setContentsMargins(0, 0, 0, 0)
        self.symbol_choice = QComboBox()
        self.symbol_choice.setAccessibleName(tr("Símbolo do mapa"))
        exchange_row.addWidget(self.symbol_choice, 1)
        self.share_symbol = QPushButton(tr("Compartilhar símbolo"))
        self.share_symbol.clicked.connect(self.send_symbol)
        exchange_row.addWidget(self.share_symbol)
        layout.addWidget(self.symbol_exchange)

        self.door_grid = QGridLayout()
        self.door_buttons = []
        for index in range(max(OPTIONS_PER_AXIS.values()) ** 2):
            button = QPushButton(self)
            button.clicked.connect(lambda _, index=index: self.choose_door(index))
            self.door_buttons.append(button)
        layout.addLayout(self.door_grid)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        footer = QHBoxLayout()
        self.difficulty_combo = difficulty_selector(
            "Portas por setor · Fácil 4, Normal 9, Difícil 16."
        )
        footer.addWidget(QLabel(tr("Dificuldade")))
        footer.addWidget(self.difficulty_combo)
        self.restart = QPushButton(tr("Nova partida"))
        self.restart.clicked.connect(self.start_over)
        footer.addWidget(self.restart)
        self.detective_toggle = QCheckBox(tr("Modo detetive"))
        self.detective_toggle.setToolTip(tr("Comece uma nova partida para aplicar o modo detetive."))
        footer.addWidget(self.detective_toggle)
        self.challenge = QPushButton(tr("Desafio"))
        menu = QMenu(self.challenge)
        menu.addAction(tr("Copiar código"), lambda: QApplication.clipboard().setText(challenge_code(self.sectors, detective=self.detective)))
        menu.addAction(tr("Abrir código…"), self.import_code)
        self.challenge.setMenu(menu)
        footer.addWidget(self.challenge)
        notebook = QPushButton(tr("Caderno de pistas"))
        notebook.clicked.connect(self.show_notebook)
        layout.addWidget(notebook)
        footer.addStretch()
        self.exit_button = QPushButton(tr("Fechar"))
        self.exit_button.clicked.connect(self.reject)
        footer.addWidget(self.exit_button)
        layout.addLayout(footer)
        self.start_over()

    @property
    def game_won(self) -> bool:
        return self.round_index == len(self.sectors)

    def load_sector(self):
        sector = self.sectors[self.round_index]
        self.history = []
        self.has_hint = False
        self.symbol_shared = False
        self.previous_color.clear()
        cross_sector = self.detective and self.round_index > 0
        self.previous_color.setVisible(cross_sector)
        if cross_sector:
            self.previous_color.addItem(tr("Cor da porta do setor anterior"), None)
            previous = self.sectors[self.round_index - 1]
            for color in sorted(previous.colors, key=tr):
                self.previous_color.addItem(tr(color), color)
        self.symbol_choice.clear()
        self.symbol_choice.addItem(tr("Escolha o símbolo do mapa"), None)
        for shape in sorted(sector.shapes, key=tr):
            self.symbol_choice.addItem(tr(shape), shape)
        self.heading.setText(tr("Setor {number} de {total} · {name}").format(
            number=self.round_index + 1, total=len(self.sectors), name=tr(sector.name),
        ))
        self.map_clue.setText(tr("Seu mapa: procure o símbolo {shape}.").format(shape=tr(sector.shape).lower()))
        self.radio.clear()
        self.question.clear()
        self.paths = list(product(sector.shapes, sector.colors))
        Random(challenge_code(self.sectors) + str(self.round_index)).shuffle(self.paths)
        for button in self.door_buttons:
            self.door_grid.removeWidget(button)
            button.hide()
        columns = len(sector.colors)
        separator = "\n" if columns == 4 else " · "
        for index, (shape, color) in enumerate(self.paths):
            button = self.door_buttons[index]
            self.door_grid.addWidget(button, index // columns, index % columns)
            button.setIcon(door_icon(DOOR_SYMBOLS[shape], DOOR_COLORS[color]))
            button.setIconSize(QSize(24, 24))
            button.setText(f"{tr(shape)}{separator}{tr(color)}")
            button.setAccessibleName(f"{tr(shape)} · {tr(color)}")
            button.show()
        self.status.setText(tr("Consulte o copiloto antes de escolher uma porta."))
        self.update_controls()

    def update_controls(self):
        idle = self.request is None
        self.ask.setEnabled(idle and not self.game_won)
        self.question.setEnabled(idle and not self.game_won)
        self.restart.setEnabled(idle)
        self.challenge.setEnabled(idle)
        self.difficulty_combo.setEnabled(idle)
        self.detective_toggle.setEnabled(idle)
        self.symbol_exchange.setVisible(self.detective and not self.game_won)
        can_share = idle and self.has_hint and not self.symbol_shared and not self.game_won
        self.symbol_choice.setEnabled(can_share)
        self.share_symbol.setEnabled(can_share)
        can_open = self.has_hint and (not self.detective or self.symbol_shared)
        self.exit_button.setEnabled(idle)
        for index, button in enumerate(self.door_buttons):
            button.setEnabled(idle and can_open and not self.game_won and index < len(self.paths))

    def append_radio(self, speaker: str, text: str):
        has_messages = not self.radio.document().isEmpty()
        self.radio.moveCursor(QTextCursor.MoveOperation.End)
        self.radio.insertPlainText(("\n\n" if has_messages else "") + f"{speaker}: {text}")
        self.radio.ensureCursorVisible()

    def ask_scout(self):
        if self.request is not None or self.game_won:
            return
        question = self.question.text().strip() or tr("Qual cor aparece no seu sensor?")
        self.question.clear()
        self.send_to_scout(question)

    def send_symbol(self):
        if self.request is not None or self.game_won or not self.detective or not self.has_hint or self.symbol_shared:
            return
        symbol = self.symbol_choice.currentData()
        if symbol is None:
            self.status.setText(tr("Escolha o símbolo do mapa"))
            self.symbol_choice.setFocus()
            return
        self.send_to_scout(tr("Meu mapa mostra {symbol}.").format(symbol=tr(symbol)), symbol=symbol)

    def send_to_scout(self, question, *, symbol=None):
        self.append_radio(tr("Você"), question)
        self.history.append({"role": "user", "content": question})
        self.status.setText(tr("Aguardando o copiloto…"))
        sector = self.sectors[self.round_index]
        self.request = ScoutRequest(
            self, self.client, self.model, sector.color if self.detective else sector.reported_color,
            self.history[-9:], detective=self.detective, symbol=symbol,
        )
        self.request.finished.connect(self.receive_hint)
        self.update_controls()
        self.request.start()

    def receive_hint(self):
        request = self.request
        self.request = None
        if request.error:
            self.history.pop()
            self.status.setText(request.error)
        else:
            sector = self.sectors[self.round_index]
            color = tr(request.color)
            reply = request.reply
            # Keep the clue consistent even if the model ignores its instructions.
            normalized = reply.casefold()
            other_color_mentioned = any(
                tr(option).casefold() in normalized
                for option in sector.colors
                if option != request.color
            )
            if color.casefold() not in normalized or other_color_mentioned:
                reply = tr("Meu sensor mostra a cor {color}.").format(color=color)
            if self.detective and not self.symbol_shared:
                if request.symbol == sector.shape:
                    self.symbol_shared = True
                    symbol = tr(sector.shape)
                    other_symbol_mentioned = any(
                        tr(option).casefold() in normalized
                        for option in sector.shapes if option != sector.shape
                    )
                    if (symbol.casefold() not in reply.casefold() or other_symbol_mentioned):
                        reply = tr(
                            "Temos as duas pistas. Procure a porta com {symbol} e a cor {color}."
                        ).format(symbol=symbol, color=color)
                elif request.symbol is not None:
                    reply = tr("Confira o símbolo no seu mapa e me diga qual aparece.")
                elif not self.has_hint and not any(mark in reply for mark in ("?", "？")):
                    reply += " " + tr("Qual símbolo aparece no seu mapa?")
            self.history.append({"role": "assistant", "content": reply})
            self.append_radio(tr("Copiloto"), reply)
            self.has_hint = True
            if self.detective and not self.symbol_shared:
                self.status.setText(tr("Compartilhe o símbolo do seu mapa para liberar as portas."))
            else:
                self.status.setText(tr("Cor informada pelo copiloto · {color}").format(color=color))
        if request.corrected:
            self.status.setText(self.status.text() + " · " + tr(NOTICE))
        request.deleteLater()
        self.update_controls()

    def choose_door(self, index: int):
        if self.request is not None or self.game_won or not self.has_hint:
            return
        sector = self.sectors[self.round_index]
        if (self.detective and not self.symbol_shared) or not 0 <= index < len(self.paths):
            return
        if self.detective and self.round_index > 0:
            previous = self.sectors[self.round_index - 1]
            if self.previous_color.currentData() != previous.color:
                self.status.setText(tr("Confirme a cor da porta do setor anterior antes de escolher."))
                return
        if self.paths[index] != (sector.shape, sector.color):
            self.status.setText(tr("Essa porta não abre. Confira o símbolo do mapa e tente outra."))
            return
        self.notebook.append(f"{tr(sector.name)} · {tr(sector.shape)} · {tr(sector.color)}")
        self.round_index += 1
        if self.game_won:
            self.heading.setText(tr("Saída encontrada!"))
            self.map_clue.setText(tr("Vocês abriram as três passagens da estação juntos."))
            self.status.setText(tr("Partida concluída. Se quiser jogar de novo, escolha Nova partida."))
            for button in self.door_buttons:
                button.hide()
            self.update_controls()
        else:
            self.load_sector()
        if self.detective:
            self.append_radio(tr("Registro da estação"), tr(
                "Porta aberta no setor {sector} · {color}"
            ).format(sector=tr(sector.name), color=tr(sector.color)))
        if sector.copilot_lies and not self.detective:
            self.append_radio(tr("Registro da estação"), tr(
                "No setor {sector}, o copiloto mentiu. A cor certa era {color}."
            ).format(sector=tr(sector.name), color=tr(sector.color)))

    def import_code(self):
        text, accepted = QInputDialog.getText(self, tr("Desafio"), tr("Código do desafio"))
        if not accepted:
            return
        try:
            sectors = decode_challenge(text)
        except (IndexError, ValueError):
            QMessageBox.warning(self, tr("Desafio"), tr("Código inválido"))
            return
        difficulty = next(key for key, size in OPTIONS_PER_AXIS.items() if size == len(sectors[0].shapes))
        self.difficulty_combo.setCurrentIndex(self.difficulty_combo.findData(difficulty))
        self.detective_toggle.setChecked(text.strip().lower().startswith("ed2-"))
        self.begin_challenge(difficulty, sectors)

    def start_over(self):
        if self.request is None:
            difficulty = self.difficulty_combo.currentData()
            self.begin_challenge(difficulty, new_sectors(difficulty))

    def show_notebook(self):
        from chat_local.customization import show_clue_notebook

        show_clue_notebook(self, self.notebook)

    def begin_challenge(self, difficulty, sectors):
        self.notebook = []
        self.round_index = 0
        self.detective = self.detective_toggle.isChecked()
        self.sectors = sectors
        chance = int(LIE_CHANCES[difficulty] * 100)
        self.rules.setText(tr(
            "O mapa indica o símbolo certo. Chance de mentira por setor · {chance}%"
        ).format(chance=chance))
        if self.detective:
            self.rules.setText(tr("Pergunte a cor ao copiloto e compartilhe o símbolo do seu mapa."))
        self.load_sector()

    def reject(self):
        if self.request is None:
            super().reject()
