from threading import Thread

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QLabel, QPushButton, QVBoxLayout

from chat_local.game_style import style_game
from chat_local.i18n import tr
from chat_local.ollama import OllamaClient, OllamaError


WINNING_LINES = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
)


def winning_line(board: list[str]) -> tuple[int, ...]:
    return next((line for line in WINNING_LINES
                 if board[line[0]] and board[line[0]] == board[line[1]] == board[line[2]]), ())


class MoveSignals(QObject):
    completed = Signal(int, str)


def request_model_move(client: OllamaClient, model: str, board: tuple[str, ...], signals: MoveSignals):
    try:
        move = client.choose_tic_tac_toe_move(model, board)
    except OllamaError as exc:
        signals.completed.emit(-1, tr(str(exc)))
    else:
        signals.completed.emit(move, "")


class TicTacToeDialog(QDialog):
    def __init__(self, parent, client: OllamaClient, model: str):
        super().__init__(parent)
        self.setWindowTitle(tr("Jogo da Velha"))
        self.client = client
        self.model = model
        self.board = [""] * 9
        self.waiting = False
        self.error = ""
        self.signals = MoveSignals()
        self.signals.completed.connect(self.model_move_ready)

        layout = QVBoxLayout(self)
        style_game(self, layout, "×", "#f3f1fc", "#ffffff", "#242044", "#5540b0", "#ffffff", "#c4bce7")
        self.setStyleSheet(self.styleSheet() + """
            #game QPushButton#square:disabled { color: #30275c; background: #e9e3f8; }
            #game QPushButton#winner:disabled {
                color: #ffffff; background: #5540b0; border: 1px solid #5540b0;
            }
        """)
        players = QLabel(tr("Você joga de X. {model} joga de O.").format(model=model))
        players.setTextFormat(Qt.TextFormat.PlainText)
        players.setWordWrap(True)
        layout.addWidget(players)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.cells = []
        for index in range(9):
            cell = QPushButton()
            cell.setFixedSize(72, 72)
            font = cell.font()
            font.setPixelSize(32)
            font.setBold(True)
            cell.setFont(font)
            cell.clicked.connect(lambda checked=False, index=index: self.play(index))
            grid.addWidget(cell, index // 3, index % 3)
            self.cells.append(cell)
        layout.addLayout(grid)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(36)
        layout.addWidget(self.status)
        self.retry = QPushButton(tr("Tentar lance novamente"))
        self.retry.clicked.connect(self.ask_model)
        layout.addWidget(self.retry)
        self.new_game = QPushButton(tr("Nova partida"))
        self.new_game.setObjectName("primary")
        self.new_game.clicked.connect(self.reset)
        layout.addWidget(self.new_game)
        self.refresh()

    def reset(self):
        if self.waiting:
            return
        self.board = [""] * 9
        self.error = ""
        self.refresh()

    def play(self, index: int):
        if not self.cells[index].isEnabled():
            return
        self.board[index] = "X"
        self.ask_model()

    def ask_model(self):
        if winning_line(self.board) or all(self.board):
            self.refresh()
            return
        if self.waiting or self.board.count("X") == self.board.count("O"):
            return
        self.error = ""
        self.waiting = True
        self.refresh()
        Thread(target=request_model_move, args=(self.client, self.model, tuple(self.board), self.signals), daemon=True).start()

    def model_move_ready(self, move: int, error: str):
        self.waiting = False
        if error or not 0 <= move < len(self.board) or self.board[move]:
            self.error = error or tr("O modelo escolheu uma casa inválida.")
        else:
            self.board[move] = "O"
        self.refresh()

    def refresh(self):
        line = winning_line(self.board)
        finished = bool(line) or all(self.board)
        human_turn = not finished and self.board.count("X") == self.board.count("O")
        for index, (cell, mark) in enumerate(zip(self.cells, self.board)):
            object_name = "winner" if index in line else "square"
            if cell.objectName() != object_name:
                cell.setObjectName(object_name)
                cell.style().unpolish(cell)
                cell.style().polish(cell)
            cell.setText(mark)
            cell.setAccessibleName(tr("Casa {number}: {mark}").format(number=index + 1, mark=mark or tr("Casa vazia")))
            cell.setEnabled(human_turn and not mark)
        if line:
            status = tr("Você venceu!") if self.board[line[0]] == "X" else tr("O modelo venceu.")
        elif finished:
            status = tr("Empate!")
        elif self.waiting:
            status = tr("{model} está escolhendo um lance…").format(model=self.model)
        else:
            status = self.error or tr("Sua vez.")
        self.status.setText(status)
        self.retry.setVisible(bool(self.error))
        self.new_game.setEnabled(not self.waiting)
