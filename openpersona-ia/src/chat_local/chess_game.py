from collections import Counter
from random import sample
from threading import Thread

from Chessnut import Game
from PySide6.QtCore import QObject, QSignalBlocker, Qt, Signal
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
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from chat_local.game_style import difficulty_selector, style_game
from chat_local.guardian import FALLBACK, NOTICE, guarded_reply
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
    review_completed = Signal(str, str)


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


def request_persona_review(
    base_url: str, signals: ModelMoveSignals, model: str, messages: list[dict],
    temperature: float, context_tokens: int, report=None,
):
    outcomes = []
    client = OllamaClient(base_url)
    client.guardian_report = report
    try:
        opinion = guarded_reply(
            client, model, messages, temperature, think=False, timeout=60,
            context_tokens=context_tokens, reply_tokens=320, on_result=outcomes.append,
        )
    except (OllamaError, OSError, ValueError, TypeError, AttributeError):
        opinion = ""
    signals.review_completed.emit(opinion or "", outcomes[-1] if outcomes else "")


def describe_moves(game: Game) -> str:
    lines = []
    for move, fen in zip(game.move_history, game.fen_history):
        position = Game(fen, validate=False)
        white = position.state.player == "w"
        color = tr("Brancas" if white else "Pretas")
        number = f"{position.state.turn}{'.' if white else '...'}"
        piece = tr(PIECE_NAMES[position.board.get_piece(Game.xy2i(move[:2])).lower()])
        lines.append(f"{number} {color} · {piece} {move}")
    return "\n".join(lines)


class ChessDialog(QDialog):
    def __init__(self, parent, client: OllamaClient, models: list[str], selected_model: str, *, personas=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Xadrez contra o modelo"))
        self.client = client
        self.signals = ModelMoveSignals()
        self.signals.completed.connect(self.model_move_ready)
        self.signals.review_completed.connect(self.persona_review_ready)
        self.match = ChessMatch()
        self.player = "w"
        self.difficulty = "normal"
        self.selected = ""
        self.waiting = False
        self.turn_error = ""
        self.personas = personas
        self.guest = None
        self.reviewing = False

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
        if self.personas is not None:
            self.guest_combo = QComboBox()
            self.guest_combo.setAccessibleName(tr("Convidar persona"))
            self.guest_combo.setToolTip(tr("Escolha um chat ou uma persona da biblioteca antes do primeiro lance. Ela comenta a partida ao final."))
            self.guest_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.guest_combo.setMinimumContentsLength(15)
            options.addRow(tr("Convidar persona"), self.guest_combo)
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
        self.history = QListWidget()
        if self.personas is None:
            side.addWidget(QLabel(tr("Lances da partida")))
            side.addWidget(self.history, 1)
        else:
            self.details = QTabWidget()
            self.details.addTab(self.history, tr("Lances da partida"))
            self.review_panel = QWidget()
            review_layout = QVBoxLayout(self.review_panel)
            self.review_status = QLabel()
            self.review_status.setTextFormat(Qt.TextFormat.PlainText)
            self.review_status.setWordWrap(True)
            review_layout.addWidget(self.review_status)
            self.review_text = QPlainTextEdit()
            self.review_text.setReadOnly(True)
            review_layout.addWidget(self.review_text)
            self.retry_review = QPushButton(tr("Tentar análise novamente"))
            self.retry_review.clicked.connect(self.start_persona_review)
            review_layout.addWidget(self.retry_review)
            self.details.addTab(self.review_panel, tr("Opinião da persona"))
            self.details.setTabVisible(1, False)
            side.addWidget(self.details, 1)
        layout.addLayout(side, 1)
        self.refresh_board()

    def refresh_guests(self):
        if self.personas is None:
            return
        selected = self.guest_combo.currentData()
        with QSignalBlocker(self.guest_combo):
            self.guest_combo.clear()
            self.guest_combo.addItem(tr("Sem persona convidada"))
            for guest in self.personas():
                self.guest_combo.addItem(guest["label"], guest)
                if selected and (guest["source"], guest["id"]) == (selected["source"], selected["id"]):
                    self.guest_combo.setCurrentIndex(self.guest_combo.count() - 1)

    def reset_match(self):
        if self.waiting or self.reviewing:
            return
        self.match = ChessMatch()
        self.player = self.color.currentData()
        self.difficulty = self.difficulty_combo.currentData()
        self.selected = ""
        self.turn_error = ""
        self.history.clear()
        self.guest = None
        if self.personas is not None:
            self.details.setTabVisible(1, False)
            self.details.setCurrentIndex(0)
            self.review_text.clear()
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
        if len(moves) == 1 and self.personas is not None:
            self.guest = self.guest_combo.currentData()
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
            if self.guest and self.match.result():
                self.start_persona_review()

    def start_persona_review(self):
        outcome = self.match.result()
        if self.reviewing or not self.guest or not outcome:
            return
        game = self.match.game
        settings = self.guest["settings"]
        model = settings.get("model", "")
        if self.models.findText(model) < 0:
            model = self.models.currentText()
        self.details.setTabVisible(1, True)
        self.details.setCurrentIndex(1)
        self.review_text.clear()
        self.review_text.hide()
        if not model:
            self.review_status.setText(tr("Nenhum modelo do Ollama disponível."))
            self.retry_review.show()
            return

        name = self.guest["name"]
        persona_prompt = settings.get("system_prompt", "")
        instruction = tr("Você é {name}, uma persona convidada para assistir a uma partida de xadrez.").format(name=name)
        instruction += " " + tr("Dê sua opinião em português em três a cinco frases. Comente o lance que encerrou a partida e, se quiser, um lance anterior. Ao citar um lance, copie seu número e suas casas do registro. Termine com uma dica geral, sem propor lances específicos.")
        history = describe_moves(game)
        game_record = "\n".join((
            tr("Cor do jogador humano: {color}").format(color=tr("Brancas" if self.player == "w" else "Pretas")),
            tr("Resultado: {outcome}").format(outcome=tr(outcome)),
            tr("Último lance: {move}").format(move=history.rsplit("\n", 1)[-1]),
            f"FEN: {game.get_fen()}",
            tr("Todos os lances, em ordem:"),
            history,
        ))
        messages = [
            {"role": "system", "content": "\n\n".join(filter(None, (persona_prompt, instruction)))},
            {"role": "user", "content": game_record},
        ]
        self.reviewing = True
        self.review_status.setText(tr("{name} está analisando a partida…").format(name=name))
        self.retry_review.hide()
        self.refresh_board()
        context_tokens = max(2048, 768 + len(game.move_history) * 24 + len(persona_prompt.encode("utf-8")))
        Thread(
            target=request_persona_review,
            args=(self.client.base_url, self.signals, model, messages,
                  settings.get("temperature", 0.7), context_tokens, getattr(self.client, "guardian_report", None)),
            daemon=True,
        ).start()

    def persona_review_ready(self, opinion: str, outcome: str):
        self.reviewing = False
        if opinion:
            self.review_status.setText(self.guest["name"])
            if outcome == "corrected":
                self.review_status.setText(self.review_status.text() + " · " + tr(NOTICE))
            self.review_text.setPlainText(opinion)
            self.review_text.show()
        else:
            self.review_status.setText(tr(FALLBACK if outcome == "blocked" else
                                          "Não foi possível obter a opinião da persona."))
        self.retry_review.setVisible(not opinion)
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
        self.new_game.setEnabled(not self.waiting and not self.reviewing and bool(model))
        self.color.setEnabled(not self.waiting)
        self.difficulty_combo.setEnabled(not self.waiting)
        self.models.setEnabled(not self.waiting and self.models.count() > 0)
        if self.personas is not None:
            self.guest_combo.setEnabled(not self.waiting and (not game.move_history or bool(outcome)))
        self.retry.setVisible(not self.waiting and not human_turn and not outcome and bool(model))
