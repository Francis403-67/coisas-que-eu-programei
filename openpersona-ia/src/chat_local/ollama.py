import json
from collections.abc import Generator, Iterator
from threading import Event, Lock
from typing import Any
from urllib import request
from urllib.error import HTTPError, URLError


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:11434"):
        self.base_url = base_url.rstrip("/")
        self._response_lock = Lock()
        self._active_response = None

    def cancel_current_request(self):
        with self._response_lock:
            response = self._active_response
        if response is not None:
            response.close()

    def list_models(self) -> list[str]:
        try:
            with request.urlopen(f"{self.base_url}/api/tags", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            raise OllamaError("Nao foi possivel acessar o Ollama.") from exc
        return [model["name"] for model in data.get("models", [])]

    def stream_chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
    ) -> Iterator[str]:
        for event_type, content in self.stream_chat_events(model, messages, temperature):
            if event_type == "content":
                yield content

    def stream_chat_events(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
        cancel_event: Event | None = None,
        think: bool | None = None,
    ) -> Generator[tuple[str, str], None, None]:
        if cancel_event is not None and cancel_event.is_set():
            return
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        }
        if think is not None:
            payload["think"] = think
        req = request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            response = request.urlopen(req, timeout=300)
            with self._response_lock:
                self._active_response = response
            try:
                if cancel_event is not None and cancel_event.is_set():
                    return
                for raw_line in response:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    if not raw_line.strip():
                        continue
                    chunk = json.loads(raw_line.decode("utf-8"))
                    if chunk.get("error"):
                        raise OllamaError(chunk["error"])
                    message = chunk.get("message", {})
                    thinking = message.get("thinking", "")
                    if thinking:
                        yield "thinking", thinking
                    content = message.get("content", "")
                    if content:
                        yield "content", content
            finally:
                with self._response_lock:
                    if self._active_response is response:
                        self._active_response = None
                response.close()
        except (HTTPError, URLError, TimeoutError) as exc:
            if cancel_event is not None and cancel_event.is_set():
                return
            raise OllamaError("O Ollama nao conseguiu gerar a resposta.") from exc
        except Exception:
            if cancel_event is not None and cancel_event.is_set():
                return
            raise
