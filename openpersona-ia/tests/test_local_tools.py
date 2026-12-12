import json

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from chat_local import app as app_module
from chat_local import local_tools
from chat_local.database import Database
from chat_local.pdf_text import read_pdf, select_passages
from chat_local.ollama import OllamaClient


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["local"])
    parent = app_module.MainWindow()
    try:
        yield parent
    finally:
        parent.close()
        parent.deleteLater()
        app.processEvents()


def test_notebook_reopens_source_and_saves_comment(window):
    database = window.database
    visible = database.create_chat("Visível", "local")
    hidden = database.create_chat("Oculto", "local")
    database.set_chat_hidden(hidden, True)
    visible_id = database.add_message(visible, "assistant", "Uma explicação para guardar.")
    hidden_id = database.add_message(hidden, "assistant", "Fora do caderno.")
    database.set_pinned(visible, visible_id, True)
    database.set_pinned(hidden, hidden_id, True)
    observed = []

    def use_notebook():
        dialog = QApplication.activeModalWidget()
        try:
            observed.append(dialog.pins.count())
            dialog.note.setPlainText("Revisar depois.")
            dialog.open_source.click()
        finally:
            dialog.reject()

    window.chat_search.setText("Filtro anterior")
    QTimer.singleShot(0, use_notebook)
    window.open_local_tool("NotebookDialog")
    assert observed == [1]
    assert window.chat_id == visible
    assert window.chat_search.text() == ""
    assert window.messages_edit.textCursor().block().text().startswith("IA")
    restored = Database(database.path)
    try:
        assert restored.research_pins()[0]["pin_note"] == "Revisar depois."
    finally:
        restored.close()


def test_draft_keeps_revision_optional_and_prompt_comparison_reuses_question(window, monkeypatch):
    window.database.save_persona_template("Autora", {"model": "local", "system_prompt": "Escreva com exemplos."})
    window.database.save_persona_template("Revisora", {"model": "local", "system_prompt": "Comente em tópicos."})
    calls = []
    replies = iter(("Rascunho inicial", "Falta um exemplo", "Rascunho revisado", "Resposta curta", "Resposta detalhada"))

    def ask(self, model, messages, receive, **options):
        calls.append((model, messages, options))
        receive(next(replies))

    monkeypatch.setattr(local_tools.LocalRequestDialog, "ask", ask)
    drafts = local_tools.DraftReviewDialog(window)
    drafts.task.setPlainText("Explique o assunto.")
    drafts.start()
    assert drafts.feedback.toPlainText() == "Falta um exemplo"
    assert len(calls) == 2 and not drafts.revised.toPlainText()
    assert json.loads(calls[1][1][-1]["content"])["draft"] == "Rascunho inicial"
    assert "Comente em tópicos." in calls[1][1][0]["content"]
    drafts.revise.click()
    assert drafts.revised.toPlainText() == "Rascunho revisado"
    assert json.loads(calls[2][1][-1]["content"])["feedback"] == "Falta um exemplo"

    comparison = local_tools.PromptComparisonDialog(window)
    comparison.question.setText("O que é gravidade?")
    comparison.prompts[0].setPlainText("Seja breve")
    comparison.prompts[1].setPlainText("Dê exemplos")
    comparison.compare()
    assert calls[3][0] == calls[4][0] == "local"
    assert calls[3][1][-1] == calls[4][1][-1]
    assert calls[3][1][0] != calls[4][1][0]
    assert [output.toPlainText() for output in comparison.outputs] == ["Resposta curta", "Resposta detalhada"]


def test_lesson_sends_previous_explanation_and_the_learners_answer(window, monkeypatch):
    sent = []
    turns = iter((
        {"explanation": "A Lua é iluminada pelo Sol.", "question": "De onde vem a luz?"},
        {"explanation": "Certo, do Sol.", "question": "Por que vemos fases?"},
    ))

    def ask(self, model, messages, receive, **options):
        sent.append(messages)
        receive(next(turns))

    monkeypatch.setattr(local_tools.LocalRequestDialog, "ask", ask)
    lesson = local_tools.LessonDialog(window)
    lesson.topic.setText("Lua")
    lesson.start()
    lesson.answer.setText("Do Sol")
    lesson.respond()
    assert "De onde vem a luz?" in sent[1][-2]["content"]
    assert sent[1][-1] == {"role": "user", "content": "Do Sol"}
    assert "Por que vemos fases?" in lesson.transcript.toPlainText()


def test_pdf_cites_only_the_selected_source_page(window, tmp_path, monkeypatch):
    path = tmp_path / "exemplo.pdf"
    write_two_page_pdf(path)
    pages = read_pdf(path)
    assert select_passages(pages, "Qual a cor da lanterna?")[0][0] == 2

    def ask(self, model, messages, receive, **options):
        evidence = json.loads(messages[-1]["content"])["passages"]
        assert evidence[0]["page"] == 2
        receive({"answer": "Amarela.", "citations": [evidence[0]["id"]]})

    monkeypatch.setattr(local_tools.LocalRequestDialog, "ask", ask)
    dialog = local_tools.PdfQuestionDialog(window)
    dialog.pdf_loaded(pages, "")
    dialog.question.setText("Qual a cor da lanterna?")
    dialog.ask_pdf()
    assert dialog.output.toPlainText() == "Amarela."
    assert dialog.sources.toPlainText() == "Página 2\nA lanterna do experimento era amarela."


def write_two_page_pdf(path):
    # A standard PDF font keeps this fixture independent of installed fonts.
    resources = b"/MediaBox [0 0 400 300] /Resources << /Font << /F1 5 0 R >> >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R " + resources + b" /Contents 6 0 R >>",
        b"<< /Type /Page /Parent 2 0 R " + resources + b" /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for text in (b"Cultivo de tomates.", b"A lanterna do experimento era amarela."):
        stream = b"BT /F1 12 Tf 40 250 Td (" + text + b") Tj ET\n"
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
    document = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(document))
        document += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(document)
    document += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        document += b"%010d 00000 n \n" % offset
    document += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(document)


def test_memory_only_unloads_an_idle_model_and_filters_performance(window, monkeypatch):
    requested = []
    loaded = [{"name": "local"}]

    def request(self, path, receive, payload=None):
        requested.append((path, payload))
        if path == "/api/ps":
            receive({"models": loaded.copy()})
        else:
            loaded.clear()
            receive({"done": True})

    monkeypatch.setattr(local_tools.LocalRequestDialog, "request", request)
    memory = local_tools.MemoryDialog(window)
    monkeypatch.setattr(window, "worker_thread", object())
    memory.unload()
    assert len(requested) == 1
    monkeypatch.setattr(window, "worker_thread", None)
    memory.unload()
    assert requested[1] == ("/api/chat", {"model": "local", "messages": [], "stream": False, "keep_alive": 0})
    assert memory.loaded.count() == 0

    window.database.record_performance("local", 0.8, 42.5, 1024**3)
    window.database.record_performance("outro", 1.2, None, None)
    history = local_tools.PerformanceDialog(window)
    history.filter.setCurrentIndex(history.filter.findData("local"))
    assert history.table.rowCount() == 1
    assert history.table.item(0, 3).text() == "42.50"
