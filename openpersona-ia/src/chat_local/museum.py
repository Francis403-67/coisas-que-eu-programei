import re
from dataclasses import dataclass
from random import sample

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QVBoxLayout,
)

from chat_local.game_style import difficulty_selector, style_game
from chat_local.i18n import tr
from chat_local.ollama import OllamaError


@dataclass(frozen=True)
class Case:
    title: str
    item: str
    room: str
    clues: str


CASES = (
    Case("A melodia esquecida", "Caixa de música", "Sala dos Relógios",
         "Uma chave dava corda à peça de madeira. Ao abrir a tampa, ouvi uma canção. Na sala, dezenas de pêndulos marcavam as horas."),
    Case("O brilho misterioso", "Cristal azul", "Galeria de Minerais",
         "A luz atravessava as facetas da peça e tingia a parede da cor do céu. Ao redor havia rochas e geodos etiquetados."),
    Case("A viagem impossível", "Bússola antiga", "Sala dos Mapas",
         "A peça de latão gasto tinha uma agulha que apontava para o norte. Nas paredes vi continentes e rotas marítimas desenhadas."),
)
QUESTION_LIMITS = {"easy": 7, "normal": 5, "hard": 3}
INSTRUCTIONS = (
    "Match the visitor's latest question to the most relevant witness observation. "
    "For broad questions choose a relevant observation not yet shown. "
    "Sound or music questions match what was heard. Room, walls or surroundings match the last observation. "
    "Return only its number. Return 0 if unrelated or unknown."
)


def observations(case):
    return re.split(r"(?<=[.。])\s*(?=\S)", tr(case.clues))


class Interview(QThread):
    def __init__(self, parent, client, model, messages):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.messages = messages
        self.reply = ""

    def run(self):
        try:
            events = self.client.stream_chat_events(
                self.model, self.messages, 0.2, think=False, timeout=45, reply_tokens=160,
            )
            self.reply = "".join(text for kind, text in events if kind == "content").strip()
        except (OllamaError, OSError, ValueError, TypeError, AttributeError):
            self.reply = ""


class MuseumDialog(QDialog):
    def __init__(self, parent, client, model):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.request = None
        self.setWindowTitle(tr("Museu das Coisas Perdidas"))
        self.resize(575, 470)
        layout = QVBoxLayout(self)
        style_game(self, layout, "⌕", "#f6efe2", "#fffdf7", "#37281f", "#93481f", "#ffffff", "#b9a384")
        header = QHBoxLayout()
        self.cases = QComboBox()
        self.cases.addItems([tr(case.title) for case in CASES])
        self.restart = QPushButton(tr("Nova partida"))
        header.addWidget(self.cases, 1)
        header.addWidget(self.restart)
        layout.addLayout(header)
        intro = QLabel(tr("Descubra a peça desaparecida e a sala onde foi parar. Você tem um único palpite."))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)
        note = QPushButton(tr("Guardar última pista"))
        note.clicked.connect(self.save_clue)
        notebook = QPushButton(tr("Caderno de pistas"))
        notebook.clicked.connect(self.show_notebook)
        notes = QHBoxLayout()
        notes.addWidget(note)
        notes.addWidget(notebook)
        layout.addLayout(notes)
        self.count = QLabel()
        layout.addWidget(self.count)
        row = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setPlaceholderText(tr("O que você viu ou ouviu?"))
        self.ask = QPushButton(tr("Perguntar"))
        row.addWidget(self.question)
        row.addWidget(self.ask)
        layout.addLayout(row)
        form = self.guess_form = QFormLayout()
        self.item = QComboBox()
        self.room = QComboBox()
        form.addRow(tr("Objeto"), self.item)
        form.addRow(tr("Sala"), self.room)
        self.difficulty_combo = difficulty_selector(
            "Limite de perguntas · Fácil 7, Normal 5, Difícil 3."
        )
        form.addRow(tr("Dificuldade"), self.difficulty_combo)
        self.challenge = QCheckBox(tr("Modo desafio"))
        self.challenge.setToolTip(tr("Comece uma nova partida para aplicar o modo desafio."))
        form.addRow(self.challenge)
        self.evidence = QComboBox()
        self.evidence.setAccessibleName(tr("Pista que indica a sala"))
        self.evidence.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.evidence.setMinimumContentsLength(18)
        form.addRow(tr("Pista que indica a sala"), self.evidence)
        layout.addLayout(form)
        self.guess = QPushButton(tr("Dar palpite"))
        layout.addWidget(self.guess)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for button in (self.ask, self.restart, self.guess):
            button.setAutoDefault(False)
        self.restart.clicked.connect(self.start)
        self.cases.currentIndexChanged.connect(self.start)
        self.question.textChanged.connect(self.refresh)
        self.question.returnPressed.connect(self.submit)
        self.ask.clicked.connect(self.submit)
        self.guess.setObjectName("primary")
        self.guess.clicked.connect(self.solve)
        self.start()
        self.item.currentIndexChanged.connect(self.refresh)
        self.room.currentIndexChanged.connect(self.refresh)
        self.evidence.currentIndexChanged.connect(self.refresh)

    def start(self):
        self.case = CASES[self.cases.currentIndex()]
        self.question_limit = QUESTION_LIMITS[self.difficulty_combo.currentData()]
        self.challenge_active = self.challenge.isChecked()
        self.finished_case = False
        self.history = []
        self.notebook = []
        self.last_clue = ""
        self.evidence.clear()
        self.evidence.addItem(tr("Escolha uma opção"), None)
        self.guess_form.setRowVisible(self.evidence, self.challenge_active)

        self.question.clear()
        self.status.clear()
        self.log.setPlainText(tr("Testemunha · Eu estava no museu quando a peça sumiu. O que quer saber?"))
        for box, choices in (
            (self.item, [case.item for case in CASES]),
            (self.room, [case.room for case in CASES]),
        ):
            box.clear()
            box.setPlaceholderText(tr("Escolha uma opção"))
            for choice in sample(choices, len(choices)):
                box.addItem(tr(choice), choice)
            box.setCurrentIndex(-1)
        self.refresh()
        self.question.setFocus()

    def refresh(self):
        idle = self.request is None
        playing = idle and not self.finished_case
        remaining = self.question_limit - len(self.history) // 2
        self.count.setText(tr("Perguntas restantes · {n}").format(n=remaining))
        self.cases.setEnabled(idle and (not self.history or self.finished_case))
        self.restart.setEnabled(idle)
        self.difficulty_combo.setEnabled(idle)
        self.challenge.setEnabled(idle)
        self.evidence.setEnabled(playing)
        self.question.setEnabled(playing and remaining > 0)
        self.ask.setEnabled(self.question.isEnabled() and bool(self.question.text().strip()))
        self.item.setEnabled(playing)
        self.room.setEnabled(playing)
        has_evidence = not self.challenge_active or self.evidence.currentData() is not None
        self.guess.setEnabled(playing and has_evidence and all(
            box.currentIndex() >= 0 for box in (self.item, self.room)
        ))

    def submit(self):
        if not self.ask.isEnabled():
            return
        choices = "\n".join(
            f"{index}. {clue}" for index, clue in enumerate(observations(self.case), 1)
        )
        question = self.question.text().strip()
        messages = [
            {"role": "system", "content": INSTRUCTIONS},
            *self.history,
            {"role": "user", "content": f"Observations:\n{choices}\nQuestion: {question}\nNumber:"},
        ]
        self.request = Interview(self, self.client, self.model, messages)
        self.request.finished.connect(self.receive)
        self.status.setText(tr("A testemunha está respondendo…"))
        self.refresh()
        self.request.start()

    def receive(self):
        request = self.request
        self.request = None
        request.deleteLater()
        self.status.clear()
        clues = [tr("Não me lembro disso. Pode perguntar sobre a peça ou a sala?"), *observations(self.case)]
        if request.reply in {str(i) for i in range(len(clues))}:
            clue_index = int(request.reply)
            topic = self.question.text().casefold()
            if re.search(r"\b(sala|paredes?|arredores|room|walls?|surroundings)\b|部屋|壁|周り", topic):
                clue_index = len(clues) - 1
            elif self.case == CASES[0] and re.search(r"\b(som|música|ouviu|sound|music|hear)\b|音|聞", topic):
                clue_index = 2
            reply = clues[clue_index]
            self.last_clue = reply if clue_index else ""
            if self.challenge_active and clue_index and self.evidence.findData(clue_index) < 0:
                self.evidence.addItem(reply, clue_index)
            question = {"role": "user", "content": self.question.text().strip()}
            self.history.extend([question, {"role": "assistant", "content": reply}])
            self.log.appendPlainText(f"\n{tr('Você')} · {question['content']}\n{tr('Testemunha')} · {reply}")
            self.question.clear()
            if len(self.history) == self.question_limit * 2:
                self.status.setText(tr("Agora escolha o objeto e a sala."))
        else:
            self.status.setText(tr("Sem resposta. Confira o Ollama e tente novamente. Você manteve a pergunta."))
        self.refresh()
        self.question.setFocus()

    def save_clue(self):
        if self.last_clue and self.last_clue not in self.notebook:
            self.notebook.append(self.last_clue)
            self.status.setText(tr("Pista guardada."))

    def show_notebook(self):
        from chat_local.customization import show_clue_notebook

        show_clue_notebook(self, self.notebook)

    def solve(self):
        if not self.guess.isEnabled():
            return
        self.finished_case = True
        won = (self.item.currentData(), self.room.currentData()) == (self.case.item, self.case.room)
        if self.challenge_active:
            won = won and self.evidence.currentData() == len(observations(self.case))
        result = tr("Caso resolvido!") if won else tr("O palpite estava incorreto.")
        self.log.appendPlainText(
            f"\n{result}\n{tr(self.case.item)} · {tr(self.case.room)}\n{tr(self.case.clues)}"
        )
        self.status.clear()
        self.refresh()

    def done(self, result):
        if self.request is None:
            super().done(result)
