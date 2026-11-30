from chat_local.app import ChatWorker, _has_repeated_thinking_loop


def test_repeated_thinking_stops_generation():
    repeated = "I need to stay cool and explain this clearly to the user. " * 3

    class LoopingClient:
        cancelled = False

        def stream_chat_events(self, *args, **kwargs):
            yield "thinking", repeated
            if not self.cancelled:
                yield "content", "This answer should never be generated."

        def cancel_current_request(self):
            self.cancelled = True

    client = LoopingClient()
    stopped = []
    worker = ChatWorker(client, "model", [], 0.7)
    worker.cancelled.connect(
        lambda answer, thinking, reason: stopped.append((answer, thinking, reason))
    )

    worker.run()

    assert _has_repeated_thinking_loop(repeated)
    assert client.cancelled
    assert stopped == [("", repeated, "repetition")]


def test_normal_thinking_does_not_trigger_loop_detection():
    assert not _has_repeated_thinking_loop(
        "I will inspect the image and explain its subject with useful details."
    )
