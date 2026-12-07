from dataclasses import dataclass
from itertools import product
from random import shuffle

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTextEdit, QVBoxLayout,
)

from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


@dataclass(frozen=True)
class Sector:
    name: str
    shape: str
    color: str
    other_shape: str
    other_color: str

    def doors(self) -> list[tuple[str, str]]:
        doors = list(product((self.shape, self.other_shape), (self.color, self.other_color)))
        shuffle(doors)
        return doors


SECTORS = (
    Sector("Observatório", "Círculo", "Azul", "Triângulo", "Verde"),
    Sector("Jardim lunar", "Estrela", "Verde", "Quadrado", "Roxo"),
    Sector("Hangar", "Triângulo", "Roxo", "Círculo", "Azul"),
)


class ScoutRequest(QThread):
    def __init__(self, parent, client: OllamaClient, model: str, color: str, history: list[dict]):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.color = color
        self.history = history
        self.reply = ""
        self.error = ""

    def run(self):
        messages = [{
            "role": "system",
            "content": (
                "Você é o copiloto de um jogo cooperativo fictício chamado Estação em Dupla. "
                f"Seu sensor diz que a porta correta tem a cor {self.color}. "
                "O jogador tem um mapa com a forma da porta. Você não vê o mapa. "
                "Compartilhe a cor correta, converse sobre o que o jogador contou e "
                "peça que ele combine cor e forma para escolher uma porta. "
                "Não invente uma forma. Responda em português, em até três frases."
            ),
        }, *self.history]
        try:
            chunks = self.client.stream_chat_events(self.model, messages, 0.2, think=False, timeout=30)
            with_content = (text for kind, text in chunks if kind == "content")
            self.reply = "".join(with_content).strip()
            if not self.reply:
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
        self.setWindowTitle(tr("Estação em Dupla"))
        self.resize(600, 465)

        layout = QVBoxLayout(self)
        self.heading = QLabel()
        heading_font = self.heading.font()
        heading_font.setPointSize(15)
        heading_font.setBold(True)
        self.heading.setFont(heading_font)
        layout.addWidget(self.heading)
        self.map_clue = QLabel()
        self.map_clue.setWordWrap(True)
        layout.addWidget(self.map_clue)
        layout.addWidget(QLabel(tr("Seu mapa indica a forma. O sensor do copiloto indica a cor.")))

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
        self.ask.clicked.connect(self.ask_scout)
        row.addWidget(self.ask)
        layout.addLayout(row)

        grid = QGridLayout()
        self.door_buttons = []
        for index in range(4):
            button = QPushButton()
            button.clicked.connect(lambda _, index=index: self.choose_door(index))
            grid.addWidget(button, index // 2, index % 2)
            self.door_buttons.append(button)
        layout.addLayout(grid)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        footer = QHBoxLayout()
        self.restart = QPushButton(tr("Nova partida"))
        self.restart.clicked.connect(self.start_over)
        footer.addWidget(self.restart)
        footer.addStretch()
        self.exit_button = QPushButton(tr("Fechar"))
        self.exit_button.clicked.connect(self.reject)
        footer.addWidget(self.exit_button)
        layout.addLayout(footer)
        self.load_sector()

    @property
    def game_won(self) -> bool:
        return self.round_index == len(SECTORS)

    def load_sector(self):
        sector = SECTORS[self.round_index]
        self.history = []
        self.has_hint = False
        self.heading.setText(tr("Setor {number} de {total} · {name}").format(
            number=self.round_index + 1, total=len(SECTORS), name=tr(sector.name),
        ))
        self.map_clue.setText(tr("Seu mapa: procure o símbolo {shape}.").format(shape=tr(sector.shape).lower()))
        self.radio.clear()
        self.question.clear()
        self.paths = sector.doors()
        for button, (shape, color) in zip(self.door_buttons, self.paths):
            button.setText(f"{tr(shape)} · {tr(color)}")
            button.show()
        self.status.setText(tr("Consulte o copiloto antes de escolher uma porta."))
        self.update_controls()

    def update_controls(self):
        idle = self.request is None
        self.ask.setEnabled(idle and not self.game_won)
        self.question.setEnabled(idle and not self.game_won)
        self.restart.setEnabled(idle)
        self.exit_button.setEnabled(idle)
        for button in self.door_buttons:
            button.setEnabled(idle and self.has_hint and not self.game_won)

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
        self.append_radio(tr("Você"), question)
        self.history.append({"role": "user", "content": question})
        self.status.setText(tr("Aguardando o copiloto…"))
        self.request = ScoutRequest(
            self, self.client, self.model, SECTORS[self.round_index].color, self.history[-9:],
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
            self.history.append({"role": "assistant", "content": request.reply})
            self.append_radio(tr("Copiloto"), request.reply)
            self.has_hint = True
            self.status.setText(tr("Combine a forma do mapa com a cor do sensor."))
        request.deleteLater()
        self.update_controls()

    def choose_door(self, index: int):
        if self.request is not None or self.game_won or not self.has_hint:
            return
        sector = SECTORS[self.round_index]
        if self.paths[index] != (sector.shape, sector.color):
            self.status.setText(tr("Essa porta não abre. Confira as duas pistas e tente outra."))
            return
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

    def start_over(self):
        if self.request is None:
            self.round_index = 0
            self.load_sector()

    def reject(self):
        if self.request is None:
            super().reject()
