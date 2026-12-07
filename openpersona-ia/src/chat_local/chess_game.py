from collections import Counter
from random import sample
from threading import Thread

from Chessnut import Game
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)

from chat_local.game_style import difficulty_selector, style_game
from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


PIECES = dict(zip("KQRBNPkqrbnp", "♔♕♖♗♘♙♚♛♜♝♞♟"))
PIECE_NAMES = {
    "k": "Rei", "q": "Dama", "r": "Torre", "b": "Bispo", "n": "Cavalo", "p": "Peão",
}
PROMOTIONS = {"Dama": "q", "Torre": "r", "Bispo": "b", "Cavalo": "n"}
PIECE_VALUES = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9}


def material_score(game: Game, player: str) -> int:
    score = 0
    for index in range(64):
        piece = game.board.get_piece(index)
        value = PIECE_VALUES.get(piece.lower(), 0)
        score += value if piece.isupper() == (player == "w") else -value
    return score


def model_candidates(fen: str, moves: tuple[str, ...], difficulty: str) -> tuple[str, ...]:
    if difficulty == "easy":
        return tuple(sample(moves, min(3, len(moves))))
    if difficulty == "normal":
        return moves

    player = fen.split()[1]
    scores = {}
    for move in moves:
        position = Game(fen)
        position.apply_move(move)
        replies = position.get_moves()
        if not replies:
            scores[move] = 100 if position.status == Game.CHECKMATE else 0
            continue
        reply_fen = position.get_fen()
        scores_after_reply = []
        for reply in replies:
            response = Game(reply_fen, validate=False)
            response.apply_move(reply)
            scores_after_reply.append(material_score(response, player))
        scores[move] = min(scores_after_reply)
    best = max(scores.values())
    return tuple(move for move in moves if scores[move] == best)


class ChessMatch:
    def __init__(self, fen: str = Game.default_fen):
        self.game = Game(fen)
        self.positions = Counter()
        self.legal_moves = ()
        self._record_position()

    def _record_position(self):
        self.legal_moves = tuple(self.game.get_moves())
        board, turn, rights, en_passant, *_ = self.game.get_fen().split()
        can_capture_en_passant = en_passant != "-" and any(
            move[2:4] == en_passant
            and self.game.board.get_piece(Game.xy2i(move[:2])).lower() == "p"
            for move in self.legal_moves
        )
        position = (board, turn, rights, en_passant if can_capture_en_passant else "-")
        self.positions[position] += 1
        self.repetitions = self.positions[position]

    def play(self, move: str) -> bool:
        if move not in self.legal_moves or self.result():
            return False
        self.game.apply_move(move)
        self._record_position()
        return True

    def result(self) -> str:
        if not self.legal_moves:
            if self.game.status == Game.CHECKMATE:
                winner = "pretas" if self.game.state.player == "w" else "brancas"
                return f"Xeque-mate. As {winner} venceram."
            return "Empate por afogamento."
        if self.repetitions >= 5:
            return "Empate por repetição de posição."
        if self.game.state.ply >= 150:
            return "Empate pela regra dos 75 lances."
        remaining = [
            (index, piece.lower()) for index in range(64)
            if (piece := self.game.board.get_piece(index)) not in " Kk"
        ]
        if not remaining or (
            len(remaining) == 1 and remaining[0][1] in "bn"
        ) or (
            all(piece == "b" for _, piece in remaining)
            and len({(index // 8 + index % 8) % 2 for index, _ in remaining}) == 1
        ):
            return "Empate por material insuficiente."
        return ""


class ModelMoveSignals(QObject):
    completed = Signal(str, str)


def request_model_move(
    client: OllamaClient, signals: ModelMoveSignals,
    model: str, fen: str, moves: tuple[str, ...], difficulty: str,
):
    try:
        move = client.choose_chess_move(model, fen, model_candidates(fen, moves, difficulty))
    except OllamaError as exc:
        signals.completed.emit("", tr(str(exc)))
    except Exception:
        signals.completed.emit("", "Não foi possível obter o lance do modelo.")
    else:
        signals.completed.emit(move, "")


class ChessDialog(QDialog):
    def __init__(self, parent, client: OllamaClient, models: list[str], selected_model: str):
        super().__init__(parent)
        self.setWindowTitle(tr("Xadrez contra o modelo"))
        self.client = client
        self.signals = ModelMoveSignals()
        self.signals.completed.connect(self.model_move_ready)
        self.match = ChessMatch()
        self.player = "w"
        self.difficulty = "normal"
        self.selected = ""
        self.waiting = False
        self.turn_error = ""

        layout = QHBoxLayout(self)
        board = QGridLayout()
        board.setAlignment(Qt.AlignmentFlag.AlignTop)
        board.setSpacing(0)
        self.ranks = []
        self.files = []
        self.cells = []
        for row in range(8):
            rank = QLabel()
            rank.setFixedWidth(22)
            rank.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.ranks.append(rank)
            board.addWidget(rank, row, 0)
            file = QLabel()
            file.setFixedHeight(22)
            file.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.files.append(file)
            board.addWidget(file, 8, row + 1)
            for column in range(8):
                index = row * 8 + column
                cell = QToolButton()
                cell.setFixedSize(49, 49)
                cell.setFont(QFont("DejaVu Sans", 25))
                cell.clicked.connect(lambda checked=False, index=index: self.select_square(index))
                board.addWidget(cell, row, column + 1)
                self.cells.append(cell)
        layout.addLayout(board)

        side = QVBoxLayout()
        style_game(self, side, "♞", "#edf3ed", "#ffffff", "#172d26", "#20634e", "#ffffff", "#91ab9e")
        options = QFormLayout()
        self.models = QComboBox()
        self.models.addItems(models)
        if selected_model:
            self.models.setCurrentText(selected_model)
        self.models.currentTextChanged.connect(self.refresh_board)
        options.addRow(tr("Modelo"), self.models)
        self.color = QComboBox()
        self.color.addItem(tr("Brancas"), "w")
        self.color.addItem(tr("Pretas"), "b")
        options.addRow(tr("Jogar de"), self.color)
        self.difficulty_combo = difficulty_selector(
            "Fácil oferece até três lances sorteados à IA. Difícil considera a resposta do adversário."
        )
        options.addRow(tr("Dificuldade"), self.difficulty_combo)
        side.addLayout(options)
        self.new_game = QPushButton(tr("Nova partida"))
        self.new_game.setObjectName("primary")
        self.new_game.clicked.connect(self.reset_match)
        side.addWidget(self.new_game)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumSize(230, 50)
        side.addWidget(self.status)
        self.retry = QPushButton(tr("Tentar lance novamente"))
        self.retry.clicked.connect(self.ask_model)
        side.addWidget(self.retry)
        side.addWidget(QLabel(tr("Lances da partida")))
        self.history = QListWidget()
        side.addWidget(self.history, 1)
        layout.addLayout(side, 1)
        self.refresh_board()

    def reset_match(self):
        if self.waiting:
            return
        self.match = ChessMatch()
        self.player = self.color.currentData()
        self.difficulty = self.difficulty_combo.currentData()
        self.selected = ""
        self.turn_error = ""
        self.history.clear()
        self.advance_turn()

    def board_index(self, index: int) -> int:
        return index if self.player == "w" else 63 - index

    def select_square(self, index: int):
        game = self.match.game
        if self.waiting or game.state.player != self.player or self.match.result() or not self.models.currentText():
            return
        square = Game.i2xy(self.board_index(index))
        candidates = [move for move in self.match.legal_moves if move[:4] == self.selected + square]
        if len(candidates) > 1:
            options = [name for name, code in PROMOTIONS.items() if self.selected + square + code in candidates]
            choice, accepted = QInputDialog.getItem(
                self, tr("Promoção"), tr("Escolha a nova peça"), [tr(name) for name in options], 0, False,
            )
            if not accepted:
                return
            candidates = [self.selected + square + PROMOTIONS[next(name for name in options if tr(name) == choice)]]
        if candidates:
            self.apply_move(candidates[0])
        else:
            self.selected = square if self.selected != square and any(
                move.startswith(square) for move in self.match.legal_moves
            ) else ""
            self.refresh_board()

    def apply_move(self, move: str):
        if not self.match.play(move):
            return
        self.selected = ""
        self.turn_error = ""
        moves = self.match.game.move_history
        number = (len(moves) + 1) // 2
        if len(moves) % 2:
            self.history.addItem(f"{number}.   {move}")
        else:
            self.history.item(number - 1).setText(f"{number}.   {moves[-2]}   ·   {move}")
        self.history.scrollToBottom()
        self.advance_turn()

    def advance_turn(self):
        if self.match.game.state.player != self.player and not self.match.result():
            self.ask_model()
        else:
            self.refresh_board()

    def ask_model(self):
        model = self.models.currentText()
        if self.waiting or self.match.game.state.player == self.player or self.match.result() or not model:
            self.refresh_board()
            return
        self.waiting = True
        self.turn_error = ""
        self.refresh_board()
        Thread(
            target=request_model_move,
            args=(self.client, self.signals, model, self.match.game.get_fen(),
                  self.match.legal_moves, self.difficulty),
            daemon=True,
        ).start()

    def model_move_ready(self, move: str, error: str):
        self.waiting = False
        if error or move not in self.match.legal_moves:
            self.turn_error = error or tr("O modelo sugeriu um lance ilegal. Tente novamente.")
            self.refresh_board()
        else:
            self.apply_move(move)

    def refresh_board(self, *_):
        game = self.match.game
        outcome = self.match.result()
        model = self.models.currentText()
        human_turn = game.state.player == self.player and not outcome and bool(model)
        destinations = {move[2:4] for move in self.match.legal_moves if move.startswith(self.selected)}
        previous = game.move_history[-1] if game.move_history else ""
        for index, cell in enumerate(self.cells):
            square = Game.i2xy(self.board_index(index))
            piece = game.board.get_piece(self.board_index(index))
            row, column = divmod(index, 8)
            color = "#faf2dc" if (row + column) % 2 == 0 else "#83ac94"
            if square in (previous[:2], previous[2:4]):
                color = "#dad086"
            if self.selected and square in destinations:
                color = "#bfd8a1"
            if square == self.selected:
                color = "#edb960"
            cell.setText(PIECES.get(piece, ""))
            description = tr(PIECE_NAMES.get(piece.lower(), "Casa vazia"))
            if piece.strip():
                description += " · brancas" if piece.isupper() else " · pretas"
            cell.setAccessibleName(f"{square} · {description}")
            cell.setEnabled(human_turn and not self.waiting)
            cell.setStyleSheet(
                f"QToolButton {{ background: {color}; color: #202822; border: 2px solid {color}; padding: 0; }}"
                " QToolButton:hover, QToolButton:focus { border-color: #293c36; }"
            )
        for index in range(8):
            self.ranks[index].setText(Game.i2xy(self.board_index(index * 8))[1])
            self.files[index].setText(Game.i2xy(self.board_index(56 + index))[0])

        if outcome:
            status = tr(outcome)
        elif not model:
            status = tr("Nenhum modelo do Ollama disponível.")
        elif self.waiting:
            status = tr("{model} está escolhendo um lance…").format(model=model)
        elif self.turn_error:
            status = self.turn_error
        elif human_turn:
            status = tr("Você está em xeque. Escolha um lance.") if game.status == Game.CHECK else tr("Sua vez.")
        else:
            status = tr("Vez de {model}.").format(model=model)
        self.status.setText(status)
        self.new_game.setEnabled(not self.waiting and bool(model))
        self.color.setEnabled(not self.waiting)
        self.difficulty_combo.setEnabled(not self.waiting)
        self.models.setEnabled(not self.waiting and self.models.count() > 0)
        self.retry.setVisible(not self.waiting and not human_turn and not outcome and bool(model))
