import chat_local.app as app_module
from chat_local.app import ChatWorker, _has_repeated_thinking_loop


def test_repeated_thinking_retries_after_closing_the_original_stream():
    repeated = "Precisa ser isso isso. " * 5
    attempts = []
    closed = []

    class LoopingClient:
        def stream_chat_events(self, model, messages, temperature, cancel_event, think):
            attempts.append((model, messages, temperature, think))
            if think is False:
                assert closed == [True]
                yield "content", "Aqui está a resposta."
                return
            try:
                yield "thinking", repeated
                raise AssertionError("O fluxo em repetição deveria ser fechado.")
            finally:
                closed.append(True)

    client = LoopingClient()
    prompt = [{"role": "user", "content": "Pergunta", "images": ["aW1hZ2Vt"]}]
    retry_reasons = []
    finished = []
    worker = ChatWorker(client, "model", prompt, 0.7)
    worker.retrying_without_thinking.connect(retry_reasons.append)
    worker.finished.connect(lambda answer, thinking: finished.append((answer, thinking)))
    worker.run()

    assert _has_repeated_thinking_loop(repeated)
    assert retry_reasons == ["repetition"]
    assert [(model, messages[1:], temperature, think) for model, messages, temperature, think in attempts] == [
        ("model", prompt, 0.7, None), ("model", prompt, 0.7, False),
    ]
    assert all("OpenPersona Guardian" in messages[0]["content"] for _, messages, _, _ in attempts)
    assert finished == [("Aqui está a resposta.", "")]


def test_similar_thinking_sentences_are_detected():
    assert _has_repeated_thinking_loop(
        "Preciso escolher um exemplo simples para responder ao usuário. "
        "Preciso escolher um exemplo claro para responder ao usuário. "
        "Preciso escolher um exemplo curto para responder ao usuário."
    )


def test_thinking_limit_stops_after_one_retry(monkeypatch):
    monkeypatch.setattr(app_module, "MAX_THINKING_CHARS", 30)
    attempts = []
    stopped = []
    thinking = "Uma análise que ultrapassa o limite."

    class LoopingClient:
        def stream_chat_events(self, *args, think):
            attempts.append(think)
            yield "thinking", thinking

    worker = ChatWorker(LoopingClient(), "model", [], 0.7)
    worker.cancelled.connect(lambda answer, trace, reason: stopped.append((answer, trace, reason)))
    worker.run()

    assert attempts == [None, False]
    assert stopped == [("", thinking, "thinking_limit")]


def test_empty_thinking_run_retries_in_direct_mode():
    attempts = []
    finished = []

    class ThinkingClient:
        def stream_chat_events(self, *args, think):
            attempts.append(think)
            if think is False:
                yield "content", "Resposta direta."
            else:
                yield "thinking", "Preciso avaliar a pergunta."
                yield "content", "\n"

    worker = ChatWorker(ThinkingClient(), "model", [], 0.7)
    worker.finished.connect(lambda answer, trace: finished.append((answer, trace)))
    worker.run()

    assert attempts == [None, False]
    assert finished == [("Resposta direta.", "")]


def test_normal_thinking_does_not_trigger_loop_detection():
    assert not _has_repeated_thinking_loop(
        "I will inspect the image and explain its subject with useful details."
    )


def test_repetitive_thinking_block_can_be_disabled():
    repeated = "I need to stay cool and explain this clearly to the user. " * 3

    class LoopingClient:
        cancelled = False

        def stream_chat_events(self, *args, **kwargs):
            yield "thinking", repeated

        def cancel_current_request(self):
            self.cancelled = True

    client = LoopingClient()
    finished = []
    worker = ChatWorker(
        client,
        "model",
        [],
        0.7,
        block_repetitive_thinking=False,
    )
    worker.finished.connect(
        lambda answer, thinking: finished.append((answer, thinking))
    )

    worker.run()

    assert not client.cancelled
    assert finished == [("", repeated)]
