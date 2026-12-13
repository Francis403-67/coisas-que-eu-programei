from threading import Event, Thread

import json
from contextlib import closing
from io import BytesIO

import pytest

from chat_local.app import ChatWorker
from chat_local.ollama import OllamaClient, OllamaError
import chat_local.ollama as ollama_module


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_list_models(monkeypatch):
    response = json.dumps({
        "models": [{"name": "qwen3.5:2b"}, {"name": "qwen3.5:4b"}]
    }).encode("utf-8")

    monkeypatch.setattr(
        ollama_module.request,
        "urlopen",
        lambda *args, **kwargs: FakeResponse(response),
    )

    assert OllamaClient().list_models() == ["qwen3.5:2b", "qwen3.5:4b"]


def test_stream_chat_includes_attached_images(monkeypatch):
    response = (
        b'{"message":{"content":"imagem vista"}}\n'
        b'{"done":true}\n'
    )
    captured = {}

    def fake_urlopen(req, **kwargs):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse(response)

    monkeypatch.setattr(ollama_module.request, "urlopen", fake_urlopen)

    chunks = list(
        OllamaClient().stream_chat(
            "qwen3-vl:4b",
            [{"role": "user", "content": "Descreva", "images": ["ZmFrZQ=="]}],
        )
    )

    assert chunks == ["imagem vista"]
    assert "OpenPersona Guardian" in captured["payload"]["messages"][0]["content"]
    assert captured["payload"]["messages"][1]["images"] == ["ZmFrZQ=="]


def test_stream_chat_events_emit_thinking_and_content(monkeypatch):
    response = (
        b'{"message":{"role":"assistant","thinking":"Analisando","content":""}}\n'
        b'{"message":{"role":"assistant","thinking":"","content":"Pronto"}}\n'
        b'{"done":true}\n'
    )
    monkeypatch.setattr(
        ollama_module.request,
        "urlopen",
        lambda *args, **kwargs: FakeResponse(response),
    )

    events = list(
        OllamaClient()._stream_chat_events(
            "qwen3.5:2b",
            [{"role": "user", "content": "Teste"}],
        )
    )

    assert events == [("thinking", "Analisando"), ("content", "Pronto")]


def test_stream_chat_events_can_disable_thinking(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        ollama_module.request,
        "urlopen",
        lambda req, **kwargs: (
            captured.update(payload=json.loads(req.data.decode("utf-8")))
            or FakeResponse(b'{"message":{"content":"Oi"},"done":true}\n')
        ),
    )

    events = list(
        OllamaClient()._stream_chat_events(
            "qwen3.5:2b",
            [{"role": "user", "content": "Oi"}],
            think=False,
        )
    )

    assert events == [("content", "Oi")]
    assert captured["payload"]["think"] is False


def test_stream_ending_before_done_reports_disconnect(monkeypatch):
    monkeypatch.setattr(
        ollama_module.request, "urlopen",
        lambda *args, **kwargs: FakeResponse(b'{"message":{"content":"Trecho inicial"}}\n'),
    )
    with closing(OllamaClient()._stream_chat_events("model", [])) as events:
        assert next(events) == ("content", "Trecho inicial")
        with pytest.raises(OllamaError, match="antes do fim"):
            next(events)


def test_cancel_current_request_closes_active_response(monkeypatch):
    class BlockingResponse:
        def __init__(self):
            self.started = Event()
            self.closed = Event()
            self.released = Event()

        def __iter__(self):
            return self

        def __next__(self):
            self.started.set()
            self.released.wait(timeout=2)
            if self.closed.is_set():
                raise AttributeError("response stream was closed")
            raise StopIteration

        def close(self):
            self.closed.set()
            self.released.set()

    response = BlockingResponse()
    monkeypatch.setattr(
        ollama_module.request,
        "urlopen",
        lambda *args, **kwargs: response,
    )
    client = OllamaClient()
    cancel_event = Event()
    errors = []

    def consume_stream():
        try:
            list(
                client._stream_chat_events(
                    "model",
                    [{"role": "user", "content": "teste"}],
                    cancel_event=cancel_event,
                )
            )
        except Exception as exc:
            errors.append(exc)

    request_thread = Thread(
        target=consume_stream
    )
    request_thread.start()
    assert response.started.wait(timeout=2)

    cancel_event.set()
    client.cancel_current_request()
    request_thread.join(timeout=2)

    assert response.closed.is_set()
    assert not request_thread.is_alive()
    assert not errors


def test_chat_worker_reports_unexpected_errors():
    class BrokenClient:
        def stream_chat_events(self, *args, **kwargs):
            raise RuntimeError("erro de teste")
            yield

    errors = []
    worker = ChatWorker(BrokenClient(), "model", [], 0.7)
    worker.failed.connect(lambda message, answer, thinking: errors.append(message))

    worker.run()

    assert errors == ["Falha inesperada ao gerar resposta (RuntimeError): erro de teste"]


def test_chat_worker_separates_thinking_from_answer():
    class ThinkingClient:
        def stream_chat_events(self, *args, **kwargs):
            yield "thinking", "Vou analisar."
            yield "content", "Resposta final."

    finished = []
    worker = ChatWorker(ThinkingClient(), "model", [], 0.7)
    worker.finished.connect(lambda answer, thinking: finished.append((answer, thinking)))

    worker.run()

    assert finished == [("Resposta final.", "Vou analisar.")]
