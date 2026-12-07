from dataclasses import dataclass, field

from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from chat_local.game_style import difficulty_selector, style_game
from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


SYMBOLS = {
    "circle": ("●", "Círculo"),
    "star": ("★", "Estrela"),
    "triangle": ("▲", "Triângulo"),
    "square": ("■", "Quadrado"),
    "hexagon": ("⬢", "Hexágono"),
    "diamond": ("◆", "Losango"),
    "moon": ("☾", "Lua"),
    "spark": ("✦", "Faísca"),
}
START = "circle"
GOAL = "square"


def symbol_text(symbol: str) -> str:
    icon, name = SYMBOLS[symbol]
    return f"{icon} {tr(name)}"


@dataclass(frozen=True)
class Piece:
    id: str
    entry: str
    exit: str


@dataclass(frozen=True)
class Stage:
    length: int
    player: tuple[Piece, ...]
    copilot: tuple[Piece, ...]

    @property
    def pieces(self) -> tuple[Piece, ...]:
        return self.player + self.copilot


STAGES = (
    Stage(3, (
        Piece("P1", "circle", "star"),
        Piece("P2", "triangle", "square"),
    ), (
        Piece("A1", "star", "triangle"),
    )),
    Stage(5, (
        Piece("P2", "triangle", "hexagon"),
        Piece("P4", "circle", "moon"),
        Piece("P1", "circle", "star"),
        Piece("P3", "diamond", "square"),
    ), (
        Piece("A3", "star", "moon"),
        Piece("A1", "star", "triangle"),
        Piece("A2", "hexagon", "diamond"),
    )),
    Stage(7, (
        Piece("P4", "spark", "square"),
        Piece("P5", "circle", "triangle"),
        Piece("P2", "star", "moon"),
        Piece("P1", "circle", "diamond"),
        Piece("P6", "star", "spark"),
        Piece("P3", "triangle", "hexagon"),
    ), (
        Piece("A2", "moon", "triangle"),
        Piece("A4", "diamond", "hexagon"),
        Piece("A3", "hexagon", "spark"),
        Piece("A1", "diamond", "star"),
        Piece("A5", "moon", "hexagon"),
    )),
)


# The original routes stay solvable at every level. The harder hands include
# additional branches, some of which only become dead ends on a later turn.
EASY_STAGES = (
    STAGES[0],
    Stage(5, tuple(piece for piece in STAGES[1].player if piece.id != "P4"),
          tuple(piece for piece in STAGES[1].copilot if piece.id != "A3")),
    Stage(7, tuple(piece for piece in STAGES[2].player if piece.id not in {"P5", "P6"}),
          tuple(piece for piece in STAGES[2].copilot if piece.id not in {"A4", "A5"})),
)
HARD_STAGES = (
    Stage(3, STAGES[0].player + (Piece("P3", "circle", "moon"),),
          STAGES[0].copilot + (Piece("A2", "moon", "diamond"),)),
    Stage(5, STAGES[1].player + (Piece("P5", "circle", "triangle"),),
          STAGES[1].copilot + (Piece("A4", "triangle", "star"),)),
    Stage(7, STAGES[2].player + (Piece("P7", "circle", "hexagon"),),
          STAGES[2].copilot + (Piece("A6", "diamond", "moon"),)),
)
STAGES_BY_DIFFICULTY = {"easy": EASY_STAGES, "normal": STAGES, "hard": HARD_STAGES}


@dataclass
class Assembly:
    stage: Stage
    chain: list[Piece] = field(default_factory=list)

    @property
    def tip(self) -> str:
        return self.chain[-1].exit if self.chain else START

    @property
    def player_turn(self) -> bool:
        return len(self.chain) % 2 == 0

    @property
    def complete(self) -> bool:
        return len(self.chain) == self.stage.length and self.tip == GOAL

    def legal_moves(self) -> tuple[Piece, ...]:
        if len(self.chain) >= self.stage.length or self.tip == GOAL:
            return ()
        hand = self.stage.player if self.player_turn else self.stage.copilot
        return tuple(piece for piece in hand if piece.entry == self.tip and piece not in self.chain)

    def play(self, piece_id: str) -> bool:
        for piece in self.legal_moves():
            if piece.id == piece_id:
                self.chain.append(piece)
                return True
        return False

    def copilot_prompt(self) -> str:
        available = ", ".join(
            f"{piece.id}: {piece.entry}->{piece.exit}"
            for piece in self.stage.pieces if piece not in self.chain
        )
        played = ", ".join(piece.id for piece in self.chain)
        legal = ", ".join(piece.id for piece in self.legal_moves())
        return (
            f"Current symbol: {self.tip}. Goal: {GOAL}. "
            f"Played pieces: {played}. Moves remaining: {self.stage.length - len(self.chain)}.\n"
            f"Pieces left (P for player, A for you): {available}.\n"
            f"Legal IDs for your turn: {legal}."
        )


class GearMoveRequest(QThread):
    def __init__(self, parent, client: OllamaClient, model: str, prompt: str):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.prompt = prompt
        self.choice = ""

    def run(self):
        messages = [
            {"role": "system", "content": (
                "You are the player's partner in a cooperative puzzle. Take turns with the player. "
                "Pieces have a fixed entry and exit. Each piece is used at most once. "
                "Choose a legal piece that leaves a path to the goal on the exact final move. "
                "Reply with just one legal piece ID, such as A1. Do not explain."
            )},
            {"role": "user", "content": self.prompt},
        ]
        try:
            chunks = self.client.stream_chat_events(
                self.model, messages, 0.1, think=False, timeout=30, reply_tokens=32,
            )
            self.choice = "".join(text for kind, text in chunks if kind == "content").strip().upper()
        except (OllamaError, OSError, ValueError, TypeError, AttributeError):
            self.choice = ""


class GearGameDialog(QDialog):
    def __init__(self, parent, client: OllamaClient, model: str):
        super().__init__(parent)
        self.client = client
        self.model = model
        self.request = None
        self.setWindowTitle(tr("Ilha das Engrenagens"))
        self.resize(715, 440)

        layout = QVBoxLayout(self)
        style_game(self, layout, "⚙", "#192429", "#24363a", "#edf6ed", "#f7c576", "#251a0b", "#607978")
        header = QHBoxLayout()
        self.progress = QLabel()
        header.addWidget(self.progress, 1)
        header.addWidget(QLabel(tr("Dificuldade")))
        self.difficulty = difficulty_selector(
            "Fácil usa só as peças da solução. Normal e Difícil acrescentam caminhos sem saída."
        )
        header.addWidget(self.difficulty)
        self.new_game = QPushButton(tr("Nova partida"))
        self.new_game.clicked.connect(self.start_game)
        header.addWidget(self.new_game)
        layout.addLayout(header)
        self.board = QLabel()
        self.board.setTextFormat(Qt.TextFormat.PlainText)
        self.board.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.board.setMinimumHeight(72)
        self.board.setStyleSheet(
            "background: #24363a; color: #f7c576; border: 1px solid #607978;"
            " border-radius: 7px; font-size: 24px; font-weight: bold;"
        )
        layout.addWidget(self.board)
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        layout.addWidget(self.guide)

        hands = QGridLayout()
        hands.addWidget(QLabel(tr("Suas peças")), 0, 0)
        hands.addWidget(QLabel(tr("Peças da IA")), 0, 1)
        self.player_hand = QVBoxLayout()
        self.ai_hand = QVBoxLayout()
        hands.addLayout(self.player_hand, 1, 0)
        hands.addLayout(self.ai_hand, 1, 1)
        hands.setColumnStretch(0, 1)
        hands.setColumnStretch(1, 1)
        hands.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addLayout(hands, 1)

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.restart = QPushButton(tr("Reiniciar fase"))
        self.restart.clicked.connect(self.restart_stage)
        footer.addWidget(self.restart)
        self.retry = QPushButton(tr("Tentar de novo"))
        self.retry.clicked.connect(self.ask_copilot)
        footer.addWidget(self.retry)
        footer.addStretch()
        self.next_stage = QPushButton()
        self.next_stage.setObjectName("primary")
        self.next_stage.clicked.connect(self.advance_stage)
        footer.addWidget(self.next_stage)
        self.close_button = QPushButton(tr("Fechar"))
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)
        self.start_game()

    def start_game(self):
        if self.request is not None:
            return
        self.active_difficulty = self.difficulty.currentData()
        self.stages = STAGES_BY_DIFFICULTY[self.active_difficulty]
        self.stage_index = 0
        self.restart_stage()

    def restart_stage(self):
        if self.request is not None:
            return
        self.assembly = Assembly(self.stages[self.stage_index])
        self.piece_buttons = {}
        for hand, pieces in (
            (self.player_hand, self.assembly.stage.player),
            (self.ai_hand, self.assembly.stage.copilot),
        ):
            while hand.count():
                hand.takeAt(0).widget().deleteLater()
            for piece in pieces:
                button = QPushButton()
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                if hand == self.player_hand:
                    button.clicked.connect(lambda checked=False, key=piece.id: self.play_player_piece(key))
                hand.addWidget(button)
                self.piece_buttons[piece.id] = button
        self.update_board()

    def update_board(self, *, invalid_reply=False):
        board = self.assembly
        symbols = [START, *(piece.exit for piece in board.chain)]
        self.board.setText("  →  ".join(SYMBOLS[symbol][0] for symbol in symbols))
        self.board.setAccessibleName(" → ".join(tr(SYMBOLS[symbol][1]) for symbol in symbols))
        difficulty_label = self.difficulty.itemText(self.difficulty.findData(self.active_difficulty))
        progress = tr("Fase {stage} de {total} · Encaixes {placed}/{length}").format(
            stage=self.stage_index + 1, total=len(self.stages), placed=len(board.chain), length=board.stage.length,
        )
        self.progress.setText(f"{difficulty_label} · {progress}")
        self.guide.setText(tr("Ponta da montagem: {tip} · Meta: {goal}").format(
            tip=symbol_text(board.tip), goal=symbol_text(GOAL),
        ))
        legal = board.legal_moves()
        player_ids = {piece.id for piece in legal} if board.player_turn else set()
        for piece in board.stage.pieces:
            button = self.piece_buttons[piece.id]
            used = piece in board.chain
            button.setEnabled(piece.id in player_ids and self.request is None)
            button.setText(
                f"{symbol_text(piece.entry)} → {symbol_text(piece.exit)}" + ("  ✓" if used else "")
            )
            button.setToolTip(tr("Peça já usada") if used else "")

        self.retry.setVisible(invalid_reply)
        self.restart.setEnabled(self.request is None)
        self.difficulty.setEnabled(self.request is None)
        self.new_game.setEnabled(self.request is None)
        self.close_button.setEnabled(self.request is None)
        self.next_stage.setVisible(board.complete)
        final_stage = self.stage_index == len(self.stages) - 1
        self.next_stage.setText(tr("Jogar novamente" if final_stage else "Próxima fase"))

        if board.complete:
            status = tr("Máquina pronta! Vocês completaram as três fases.") if final_stage else tr("Montagem concluída!")
        elif not legal:
            status = tr("Sem saída em {symbol}. Reinicie a fase para tentar outro caminho.").format(
                symbol=symbol_text(board.tip),
            )
        elif self.request is not None:
            status = tr("A IA está escolhendo uma peça…")
        elif invalid_reply:
            status = tr("A IA não retornou uma jogada válida. Tente de novo.")
        else:
            status = tr("Sua vez. Escolha uma peça que encaixe na ponta.")
        self.status.setText(status)

    def play_player_piece(self, piece_id):
        if self.assembly.player_turn and self.assembly.play(piece_id):
            if self.assembly.legal_moves():
                self.ask_copilot()
            else:
                self.update_board()

    def ask_copilot(self):
        if self.request is not None or self.assembly.player_turn or not self.assembly.legal_moves():
            return
        self.request = GearMoveRequest(self, self.client, self.model, self.assembly.copilot_prompt())
        self.request.finished.connect(self.receive_move)
        self.update_board()
        self.request.start()

    def receive_move(self):
        request = self.request
        self.request = None
        valid = self.assembly.play(request.choice)
        request.deleteLater()
        self.update_board(invalid_reply=not valid)

    def advance_stage(self):
        if not self.assembly.complete:
            return
        if self.stage_index == len(self.stages) - 1:
            self.start_game()
        else:
            self.stage_index += 1
            self.restart_stage()

    def reject(self):
        if self.request is None:
            super().reject()
