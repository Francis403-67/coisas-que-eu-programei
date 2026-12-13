import json
from collections.abc import Generator, Iterator
from threading import Event, Lock, Thread
from typing import Any
from urllib import request
from urllib.error import HTTPError, URLError


from chat_local.guardian import guarded_reply, protect_messages


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    supports_stream_metrics = True

    def __init__(self, base_url: str = "http://127.0.0.1:11434"):
        self.base_url = base_url.rstrip("/")
        self._response_lock = Lock()
        self._active_response = None

    def cancel_current_request(self):
        with self._response_lock:
            response = self._active_response
        if response is not None:
            # Closing a buffered response can wait for a concurrent read to finish.
            Thread(target=response.close, daemon=True).start()

    def list_models(self) -> list[str]:
        return [name for name, _ in self.list_model_details()]

    def list_model_details(self) -> list[tuple[str, int | None]]:
        try:
            with request.urlopen(f"{self.base_url}/api/tags", timeout=5) as response:
                data = json.load(response)
            return [(model["name"], model.get("size")) for model in data.get("models", [])]
        except OSError as exc:
            raise OllamaError("Não foi possível acessar o Ollama.") from exc
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise OllamaError("O Ollama retornou uma lista de modelos inválida.") from exc

    def model_info(self, model: str) -> dict:
        req = request.Request(
            f"{self.base_url}/api/show",
            data=json.dumps({"model": model}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=3) as response:
                body = json.load(response)
            if not isinstance(body, dict):
                raise ValueError
            return body
        except (OSError, ValueError) as exc:
            raise OllamaError("Não foi possível consultar os detalhes do modelo.") from exc

    def pull_model(self, model: str) -> Iterator[dict[str, Any]]:
        pull_request = request.Request(
            f"{self.base_url}/api/pull",
            data=json.dumps({"model": model, "stream": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(pull_request, timeout=120) as response:
                for line in response:
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        raise OllamaError("O Ollama retornou um progresso inválido.")
                    if event.get("error"):
                        raise OllamaError(str(event["error"]))
                    yield event
                    if event.get("status") == "success":
                        return
        except HTTPError as exc:
            with exc:
                try:
                    message = json.load(exc).get("error")
                except (AttributeError, OSError, ValueError):
                    message = None
            raise OllamaError(message or f"O download falhou (HTTP {exc.code}).") from exc
        except OSError as exc:
            raise OllamaError("A conexão com o Ollama falhou durante o download.") from exc
        except ValueError as exc:
            raise OllamaError("O Ollama retornou um progresso inválido.") from exc
        raise OllamaError("O Ollama encerrou o download sem confirmar a conclusão.")

    def stream_chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
    ) -> Iterator[str]:
        answer = guarded_reply(self, model, messages, temperature)
        if answer:
            yield answer

    def choose_chess_move(self, model: str, position: str, legal_moves: tuple[str, ...]) -> str:
        moves = ", ".join(legal_moves)
        payload = {
            "model": model,
            "stream": False,
            "think": False,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Play standard chess as the side to move. Return only a JSON object "
                        'with the field "move" containing one of the listed UCI moves.'
                    ),
                },
                {
                    "role": "user",
                    "content": f"Position (FEN): {position}\nLegal UCI moves: {moves}",
                },
            ],
            "format": {
                "type": "object",
                "properties": {"move": {"type": "string", "enum": list(legal_moves)}},
                "required": ["move"],
                "additionalProperties": False,
            },
            "options": {"temperature": 0.2, "num_predict": 48},
        }
        try:
            payload["messages"] = protect_messages(payload["messages"])
            with request.urlopen(self._chat_request(payload), timeout=150) as response:
                data = json.load(response)
        except TimeoutError as exc:
            raise OllamaError("O modelo demorou demais para jogar. Tente novamente.") from exc
        except OSError as exc:
            raise OllamaError("Não foi possível pedir o lance ao Ollama.") from exc
        except ValueError as exc:
            raise OllamaError("O Ollama retornou uma resposta inválida para a partida.") from exc

        try:
            move = json.loads(data["message"]["content"])["move"]
        except (KeyError, TypeError, ValueError) as exc:
            raise OllamaError("O modelo não devolveu um lance válido.") from exc
        if not isinstance(move, str) or move not in legal_moves:
            raise OllamaError("O modelo sugeriu um lance ilegal. O tabuleiro foi preservado.")
        return move

    def _chat_request(self, payload: dict) -> request.Request:
        return request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    def choose_tic_tac_toe_move(self, model: str, board: tuple[str, ...]) -> int:
        available = [index for index, mark in enumerate(board, 1) if not mark]
        squares = [mark or str(index) for index, mark in enumerate(board, 1)]
        rows = "\n".join(" | ".join(squares[start:start + 3]) for start in (0, 3, 6))
        payload = {
            "model": model, "stream": False, "think": False,
            "messages": [
                {"role": "system", "content": (
                    "Play tic-tac-toe as O. X is your opponent. Choose one numbered empty square. "
                    "Win with a third O in a row, column, or diagonal if you can. Otherwise block "
                    "an immediate win by X. Return only the JSON object with your square number."
                )},
                {"role": "user", "content": f"Board:\n{rows}\nEmpty squares: {available}"},
            ],
            "format": {
                "type": "object",
                "properties": {"square": {"type": "integer", "enum": available}},
                "required": ["square"], "additionalProperties": False,
            },
            "options": {"temperature": 0.1, "num_ctx": 2048, "num_predict": 32},
        }
        try:
            payload["messages"] = protect_messages(payload["messages"])
            with request.urlopen(self._chat_request(payload), timeout=45) as response:
                square = json.loads(json.load(response)["message"]["content"])["square"]
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise OllamaError("Não foi possível obter a jogada do Ollama.") from exc
        if type(square) is not int or square not in available:
            raise OllamaError("O modelo escolheu uma casa inválida.")
        return square - 1

    def _stream_chat_events(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
        cancel_event: Event | None = None,
        think: bool | None = None,
        *,
        timeout: float = 300,
        context_tokens: int | None = None,
        reply_tokens: int | None = None,
        report_metrics: bool = False,
    ) -> Generator[tuple[str, str], None, None]:
        """Internal stream for callers that buffer and validate via Guardian."""
        if cancel_event is not None and cancel_event.is_set():
            return
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        }
        if context_tokens is not None:
            payload["options"]["num_ctx"] = context_tokens
        if reply_tokens is not None:
            payload["options"]["num_predict"] = reply_tokens
        if think is not None:
            payload["think"] = think
        req = self._chat_request(payload)

        try:
            response = request.urlopen(req, timeout=timeout)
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
                        raise OllamaError("O Ollama nao conseguiu gerar a resposta.")
                    message = chunk.get("message", {})
                    thinking = message.get("thinking", "")
                    if thinking:
                        yield "thinking", thinking
                    content = message.get("content", "")
                    if content:
                        yield "content", content
                    if chunk.get("done") is True:
                        if report_metrics:
                            yield "metrics", json.dumps({
                                "tokens": chunk.get("eval_count"),
                                "prompt_tokens": chunk.get("prompt_eval_count"),
                                "duration": chunk.get("eval_duration"),
                            })
                        return
                if cancel_event is None or not cancel_event.is_set():
                    raise OllamaError("A conexão com o Ollama foi encerrada antes do fim da resposta.")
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
