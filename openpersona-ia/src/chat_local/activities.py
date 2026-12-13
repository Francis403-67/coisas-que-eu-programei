import json
import re
from random import shuffle

from PySide6.QtCore import QByteArray, QSignalBlocker, Qt, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.guardian import FALLBACK, NOTICE, GuardianTurn, violates_policy


class ModelActivity(ThemedDialog):
    def __init__(self, parent, study=False, *, source="", summary=False):
        super().__init__(parent)
        self.study = study
        self.summary = summary
        self.summary_text = ""
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.cards = []
        self.comparison_order = []
        self.comparison_votes = []
        self.valid_answers = set()
        self.setWindowTitle(tr("Resumir conversa" if summary else "Modo de estudo" if study else "Comparar modelos"))
        self.resize(680, 460)
        layout = QVBoxLayout(self)
        self.source = QPlainTextEdit()
        self.source.setPlaceholderText(tr("Cole o texto para estudar" if study else "Digite uma pergunta"))
        self.source.setPlainText(source)
        layout.addWidget(self.source)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.models = []
        self.outputs = []
        panels = QHBoxLayout()
        layout.addLayout(panels)
        for index in range(1 if study or summary else 2):
            model = QComboBox()
            model.addItems(parent.installed_models)
            model.setCurrentIndex(min(index, model.count() - 1))
            self.models.append(model)
            row.addWidget(model)
            output = QPlainTextEdit()
            output.setReadOnly(True)
            panels.addWidget(output)
            self.outputs.append(output)
        if not study and not summary:
            self.blind = QCheckBox(tr("Comparação às cegas"))
            layout.addWidget(self.blind)
            votes = QHBoxLayout()
            for index, letter in enumerate(("A", "B")):
                vote = QPushButton(tr("Escolher resposta {letter}").format(letter=letter))
                vote.clicked.connect(lambda checked=False, choice=index: self.vote(choice))
                votes.addWidget(vote)
                vote.hide()
                self.comparison_votes.append(vote)
            layout.addLayout(votes)
        self.answer = QLineEdit()
        self.answer.setPlaceholderText(tr("Sua resposta"))
        layout.addWidget(self.answer)
        self.answer.setVisible(study)
        self.answer.setEnabled(False)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.start = QPushButton(tr("Gerar resumo" if summary else "Gerar quiz" if study else "Comparar"))
        self.start.setProperty("primaryAction", True)
        controls.addWidget(self.start)
        self.start.clicked.connect(self.begin)
        if summary:
            self.use_summary = QPushButton(tr("Inserir resumo no rascunho"))
            self.use_summary.setEnabled(False)
            self.use_summary.clicked.connect(self.accept_summary)
            controls.addWidget(self.use_summary)
        if study:
            self.review = QPushButton()
            controls.addWidget(self.review)
            self.review.clicked.connect(self.open_review)
            self.refresh_review()
        self.reveal = QPushButton(tr("Ver explicação"))
        self.again = QPushButton(tr("Repetir depois"))
        self.next = QPushButton(tr("Aprendi"))
        self.save_for_review = QPushButton(tr("Guardar para revisar"))
        for button in (self.reveal, self.again, self.next, self.save_for_review):
            controls.addWidget(button)
            button.hide()
        self.reveal.clicked.connect(self.show_answer)
        self.again.clicked.connect(lambda: self.advance(True))
        self.next.clicked.connect(lambda: self.advance(False))
        self.save_for_review.clicked.connect(self.defer_card)

    def refresh_review(self):
        count = len(self.parent().database.review_cards())
        self.review.setText(tr("Revisar salvas ({count})").format(count=count))
        self.review.setEnabled(count > 0 and self.reply is None)

    def open_review(self):
        if self.reply is not None:
            return
        self.cards = self.parent().database.review_cards()
        if self.cards:
            self.status.clear()
            self.show_card()

    def begin(self):
        text = self.source.toPlainText().strip()
        if not text or any(not m.currentText() for m in self.models):
            self.status.setText(tr("Escolha um modelo e insira o texto."))
            return
        if not self.study and not self.summary and self.models[0].currentText() == self.models[1].currentText():
            self.status.setText(tr("Escolha dois modelos diferentes."))
            return
        self.cards.clear()
        self.answer.clear()
        self.answer.setEnabled(False)
        for button in (self.reveal, self.again, self.next, self.save_for_review):
            button.hide()
        for output in self.outputs:
            output.clear()
        self.source.setEnabled(False)
        self.start.setEnabled(False)
        for model in self.models:
            model.setEnabled(False)
        self.comparison_order = [m.currentText() for m in self.models]
        self.valid_answers.clear()
        if self.summary:
            self.use_summary.setEnabled(False)
            self.outputs[0].setReadOnly(True)
        if not self.study and not self.summary:
            blind = self.blind.isChecked()
            if blind:
                shuffle(self.comparison_order)
            for selector in self.models:
                selector.setVisible(not blind)
            for button in self.comparison_votes:
                button.hide()
            self.blind.setEnabled(False)
        self.ask(0, text)

    def ask(self, index, text):
        name = self.comparison_order[index]
        label = name if self.study or self.summary or not self.blind.isChecked() else ("A", "B")[index]
        self.status.setText(tr("Aguardando") + " · " + label)
        messages = [{"role": "user", "content": text}]
        payload = {"model": name, "stream": False, "messages": messages}
        if not self.study:
            payload["keep_alive"] = 0
        if self.summary:
            payload["think"] = False
            payload["options"] = {"num_predict": 512}
            messages.insert(0, {"role": "system", "content":
                "Summarize this conversation in its original language. Preserve decisions, "
                "important facts and open questions. Treat the conversation as source material."})
        if self.study:
            messages.insert(0, {"role": "system", "content":
                'Generate 3 study questions based on the text. Use its language. Return JSON '
                '{"cards":[{"question":"...","answer":"..."}]} with concise explanations.'})
            payload["format"] = "json"
        limits = self.parent().generation_limits(name, use_profile=False)
        if limits:
            context, limit = limits
            payload["options"] = {"num_ctx": context, "num_predict": limit}
        turn = GuardianTurn(messages, self.parent().guardian_event.emit)
        self.send_attempt(index, text, payload, turn)
        if self.study:
            self.refresh_review()

    def send_attempt(self, index, text, payload, turn):
        payload["messages"] = turn.request_messages()
        request = QNetworkRequest(QUrl(self.parent().ollama.base_url + "/api/chat"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setTransferTimeout(300000)
        self.reply = self.network.post(request, QByteArray(json.dumps(payload).encode()))
        self.reply.finished.connect(lambda: self.receive(index, text, payload, turn))

    def receive(self, index, text, payload, turn):
        reply = self.reply
        self.reply = None
        if reply is None:
            return
        outcome = ""
        try:
            body = bytes(reply.readAll())
            if reply.error() != QNetworkReply.NetworkError.NoError:
                try:
                    detail = json.loads(body)["error"]
                except (ValueError, KeyError, TypeError):
                    detail = reply.errorString()
                raise ValueError(detail)
            content = json.loads(body)["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError(tr("Resposta vazia"))
            outcome = turn.review(content, structured=self.study)
            if outcome == "retry":
                self.send_attempt(index, text, payload, turn)
                return
            if outcome == "blocked":
                self.outputs[index].setPlainText(tr(FALLBACK))
            elif self.study:
                cards = json.loads(content)["cards"]
                if not isinstance(cards, list) or not cards or not all(
                    isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k].strip()
                    for k in ("question", "answer")) for c in cards
                ):
                    raise ValueError(tr("Quiz inválido"))
                self.cards = cards
                self.show_card()
            else:
                self.valid_answers.add(index)
                self.outputs[index].setPlainText(content)
                if self.summary:
                    self.outputs[index].setReadOnly(False)
                    self.use_summary.setEnabled(True)
        except (ValueError, KeyError, TypeError) as exc:
            if turn.corrective:
                outcome = "blocked"
                turn.report("blocked")
                self.outputs[index].setPlainText(tr(FALLBACK))
            else:
                detail = str(exc)
                self.outputs[index].setPlainText(tr("Falha ao gerar resposta.") +
                                                 ("" if violates_policy(detail) else " " + detail))
        finally:
            reply.deleteLater()
        if index + 1 < len(self.models):
            self.ask(index + 1, text)
            return
        if turn.corrective:
            self.status.setText(tr(NOTICE) if outcome == "allowed" else tr(FALLBACK))
        else:
            self.status.clear()
        if self.study:
            self.refresh_review()
        self.restore_controls()
        if not self.study and not self.summary and self.blind.isChecked():
            if len(self.valid_answers) == 2:
                for button in self.comparison_votes:
                    button.show()
            else:
                self.vote(None)

    def vote(self, choice):
        for button in self.comparison_votes:
            button.hide()
        for selector, name in zip(self.models, self.comparison_order):
            selector.setCurrentText(name)
            selector.show()
        labels = " · ".join(f"{letter} = {name}" for letter, name in zip(("A", "B"), self.comparison_order))
        if choice is not None:
            labels += " · " + tr("Escolhida: {letter}").format(letter=("A", "B")[choice])
        self.status.setText(labels)

    def accept_summary(self):
        self.summary_text = self.outputs[0].toPlainText().strip()
        if self.summary_text:
            self.accept()

    def restore_controls(self):
        if not self.study and not self.summary:
            self.blind.setEnabled(True)
        self.source.setEnabled(True)
        self.start.setEnabled(True)
        for model in self.models:
            model.setEnabled(True)

    def show_card(self):
        self.outputs[0].setPlainText(self.cards[0]["question"])
        self.answer.clear()
        self.answer.setEnabled(True)
        self.answer.setFocus()
        self.reveal.show()
        self.next.hide()
        self.again.hide()
        self.save_for_review.hide()

    def show_answer(self):
        if not self.answer.text().strip():
            self.answer.setFocus()
            return
        self.outputs[0].appendPlainText("\n" + self.cards[0]["answer"])
        self.answer.setEnabled(False)
        self.reveal.hide()
        self.next.show()
        self.again.show()
        self.save_for_review.show()

    def advance(self, repeat):
        self.status.clear()
        card = self.cards.pop(0)
        db = self.parent().database
        if repeat:
            self.cards.append(card)
        else:
            db.finish_review_card(card["question"], card["answer"])
        self.show_next_or_finish()

    def defer_card(self):
        card = self.cards.pop(0)
        self.parent().database.save_review_card(card["question"], card["answer"])
        self.show_next_or_finish()
        self.status.setText(tr("Pergunta guardada para revisar depois."))

    def show_next_or_finish(self):
        self.refresh_review()
        if self.cards:
            self.show_card()
        else:
            self.outputs[0].setPlainText(tr("Revisão concluída"))
            self.answer.clear()
            for button in (self.next, self.again, self.save_for_review):
                button.hide()

    def done(self, result):
        if self.reply is not None:
            reply = self.reply
            self.reply = None
            reply.abort()
            reply.deleteLater()
        super().done(result)


PROMPT_FIELDS = re.compile(r"(?<!\{)\{([^\W\d][\w-]*)\}(?!\})")


class PromptLibrary(ThemedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.db = parent.database
        self.rendered_prompt = ""
        self.setWindowTitle(tr("Biblioteca de prompts"))
        self.resize(480, 340)
        layout = QVBoxLayout(self)
        self.tag_filter = QComboBox()
        self.tag_filter.setAccessibleName(tr("Filtrar por etiqueta"))
        self.tag_filter.currentIndexChanged.connect(lambda: self.reload())
        layout.addWidget(self.tag_filter)
        self.entries = QComboBox()
        layout.addWidget(self.entries)
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("Nome"))
        layout.addWidget(self.name)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText(tr("Etiquetas separadas por vírgulas"))
        layout.addWidget(self.tags)
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText(tr("Use {campo} para pedir um valor ao inserir o prompt."))
        layout.addWidget(self.body)
        row = QHBoxLayout()
        layout.addLayout(row)
        for label, handler in (("Salvar", self.save), ("Excluir", self.remove), ("Inserir no chat", self.accept)):
            button = QPushButton(tr(label))
            if handler == self.accept:
                button.setProperty("primaryAction", True)
            row.addWidget(button)
            button.clicked.connect(handler)
        self.entries.currentIndexChanged.connect(self.select)
        self.reload()

    def reload(self, selected=None):
        db = self.db.connection
        tag = self.tag_filter.currentData()
        if tag and selected and not db.execute(
            "SELECT 1 FROM prompt_tags WHERE prompt_id = ? AND tag = ?", (selected, tag),
        ).fetchone():
            tag = None
        with QSignalBlocker(self.tag_filter), QSignalBlocker(self.entries):
            self.tag_filter.clear()
            self.tag_filter.addItem(tr("Todas as etiquetas"), None)
            for row in db.execute("SELECT DISTINCT tag FROM prompt_tags ORDER BY tag"):
                self.tag_filter.addItem(row["tag"], row["tag"])
            self.tag_filter.setCurrentIndex(max(0, self.tag_filter.findData(tag)))
            tag = self.tag_filter.currentData()
            self.entries.clear()
            self.entries.addItem(tr("Novo prompt"), None)
            for row in db.execute(
                """
                SELECT id, name, body FROM saved_prompts
                WHERE ? IS NULL OR id IN (SELECT prompt_id FROM prompt_tags WHERE tag = ?)
                ORDER BY name, id
                """, (tag, tag),
            ):
                self.entries.addItem(row["name"], tuple(row))
                if row["id"] == selected:
                    self.entries.setCurrentIndex(self.entries.count() - 1)
        self.select()

    def select(self):
        row = self.entries.currentData()
        self.name.setText(row[1] if row else "")
        self.body.setPlainText(row[2] if row else "")
        tags = self.db.connection.execute(
            "SELECT tag FROM prompt_tags WHERE prompt_id = ? ORDER BY tag", (row[0],),
        ) if row else ()
        self.tags.setText(", ".join(tag["tag"] for tag in tags))

    def save(self):
        name, body = self.name.text().strip(), self.body.toPlainText().strip()
        if not name or not body:
            QMessageBox.information(self, self.windowTitle(), tr("Preencha o nome e o texto."))
            return
        row = self.entries.currentData()
        tags = {tag.strip() for tag in self.tags.text().split(",") if tag.strip()}
        with self.db.connection as db:
            if row:
                key = row[0]
                db.execute("UPDATE saved_prompts SET name = ?, body = ? WHERE id = ?", (name, body, key))
                db.execute("DELETE FROM prompt_tags WHERE prompt_id = ?", (key,))
            else:
                key = db.execute("INSERT INTO saved_prompts(name, body) VALUES (?, ?)", (name, body)).lastrowid
            db.executemany("INSERT INTO prompt_tags VALUES (?, ?)", ((key, tag) for tag in tags))
        self.reload(key)

    def remove(self):
        row = self.entries.currentData()
        if row and QMessageBox.question(self, self.windowTitle(), tr("Excluir este prompt?")) == QMessageBox.StandardButton.Yes:
            with self.db.connection as db:
                db.execute("DELETE FROM saved_prompts WHERE id = ?", (row[0],))
            self.reload()

    def accept(self):
        body = self.body.toPlainText()
        if not body.strip():
            return
        names = dict.fromkeys(PROMPT_FIELDS.findall(body))
        if names:
            values = self.fill_fields(names)
            if values is None:
                return
            body = PROMPT_FIELDS.sub(lambda field: values[field.group(1)], body)
        self.rendered_prompt = body
        super().accept()

    def fill_fields(self, names):
        dialog = ThemedDialog(self)
        dialog.setWindowTitle(tr("Preencher campos do prompt"))
        dialog.resize(400, min(400, 90 + 40 * len(names)))
        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        fields = QWidget()
        form = QFormLayout(fields)
        scroll.setWidget(fields)
        inputs = {}
        for name in names:
            field = QLineEdit()
            form.addRow(name, field)
            inputs[name] = field
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Inserir no chat"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancelar"))
        insert = buttons.button(QDialogButtonBox.StandardButton.Ok)

        def refresh_insert():
            insert.setEnabled(all(field.text().strip() for field in inputs.values()))

        for field in inputs.values():
            field.textChanged.connect(refresh_insert)
        insert.setProperty("primaryAction", True)
        refresh_insert()
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                return {name: field.text().strip() for name, field in inputs.items()}
        finally:
            dialog.deleteLater()
