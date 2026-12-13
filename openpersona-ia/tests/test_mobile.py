from io import BytesIO
import json
from pathlib import Path
from threading import Thread
from time import monotonic
from urllib.request import urlopen
from uuid import uuid4

import pytest
from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chat_local import app as ui
from chat_local.mobile.auth import MobileAuth, PAIR_TTL, SESSION_TTL
from chat_local.mobile.controller import MobileController, Rejected, check_uploads
from chat_local.mobile.server import MobileRouter, MobileServer, Reply, private_address


def touch(client, router, path, **kwargs):
    return client.post(path, base_url=router.origin, headers={"Origin": router.origin, **kwargs.pop("headers", {})}, **kwargs)


def pair(client, router):
    assert touch(client, router, "/api/pair", json={"code": router.auth.new_code(), "name": "Phone"}).status_code == 200
    assert touch(client, router, "/api/claim", json={}).json["state"] == "waiting"
    pending, _ = router.auth.devices()
    assert router.auth.approve(pending[0].id, True)
    response = touch(client, router, "/api/claim", json={})
    assert response.json["state"] == "ready"
    csrf = client.get("/api/session", base_url=router.origin).json["csrf"]
    return csrf, response


def wait(check):
    end = monotonic() + 7
    while not check() and monotonic() < end:
        QTest.qWait(15)
    assert check()


def test_private_server_lifecycle():
    assert private_address("192.168.50.1") and private_address("100.91.45.12")
    assert not private_address("0.0.0.0") and not private_address("8.8.8.8")
    with pytest.raises(ValueError):
        MobileServer("127.0.0.1", 0, lambda *_: Reply({}))
    with pytest.raises(ValueError):
        MobileServer("0.0.0.0", 0, lambda *_: Reply({}), allow_http=True)
    server = MobileServer("127.0.0.1", 0, lambda *_: Reply({}), allow_http=True)
    server.start()
    try:
        with urlopen(server.router.origin, timeout=2) as response:
            assert b"OpenPersona Mobile" in response.read()
            assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    finally:
        server.stop()
    assert not server.thread.is_alive()


def test_pairing_scope_cookie_csrf_rate_revocation_and_logout():
    router = MobileRouter("127.0.0.1", 8765, True, lambda *_: Reply({"ok": True}))
    client = router.app.test_client()
    assert client.get("/api/state", base_url=router.origin).status_code == 401
    assert client.get("/", base_url="https://bad.example:8765").status_code == 403
    assert touch(client, router, "/api/pair", json={}, headers={"Origin": "https://bad.test"}).status_code == 403
    assert client.get("/api/session", base_url=router.origin, headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    for _ in range(6):
        assert touch(client, router, "/api/pair", json={"code": "00000000"}).status_code == 403
    assert touch(client, router, "/api/pair", json={"code": "00000000"}).status_code == 429
    router.auth.attempts.clear()
    csrf, response = pair(client, router)
    session_cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("op_mobile="))
    assert all(option in session_cookie for option in ("Secure", "HttpOnly", "SameSite=Strict"))
    assert touch(client, router, "/api/action/send", json={}).status_code == 403
    assert touch(client, router, "/api/action/send", json={}, headers={"X-OP-CSRF": csrf}).status_code == 200
    router.auth.revoke(router.auth.devices()[1][0].id)
    assert client.get("/api/state", base_url=router.origin).status_code == 401
    csrf, _ = pair(client, router)
    assert touch(client, router, "/api/logout", json={}, headers={"X-OP-CSRF": csrf}).status_code == 200
    assert client.get("/api/state", base_url=router.origin).status_code == 401


def test_code_and_session_expiry():
    now = [0]
    auth = MobileAuth(lambda: now[0])
    code = auth.new_code()
    now[0] = PAIR_TTL + 1
    assert auth.ask(code, "Phone", "127.0.0.1") == ("code", None)
    _, ticket = auth.ask(auth.new_code(), "Phone", "127.0.0.1")
    assert auth.approve(auth.devices()[0][0].id, True)
    _, token = auth.claim(ticket, "127.0.0.1")
    assert auth.session(token) is not None
    assert len(next(iter(auth.sessions))) == 32 and token not in auth.sessions
    assert auth.claim(ticket, "127.0.0.1") == ("expired", None)
    now[0] += SESSION_TTL
    assert auth.session(token) is None


class Ollama:
    def __init__(self):
        self.requests = []
        self.reply = "Resposta **verificada**."
        self.fail = False

    def list_models(self):
        return ["local"]

    def stream_chat_events(self, model, messages, *args, **kwargs):
        self.requests.append(messages)
        if self.fail:
            raise ui.OllamaError("simulated offline")
        yield "content", self.reply

    def cancel_current_request(self):
        pass

    def choose_chess_move(self, model, fen, moves):
        return "e7e5" if "e7e5" in moves else moves[0]


@pytest.fixture
def mobile(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    client = Ollama()
    monkeypatch.setattr(ui, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(ui, "OllamaClient", lambda: client)
    window = ui.MainWindow()
    window.mobile = controller = MobileController(window)
    controller.start("127.0.0.1", 0, allow_http=True)
    router = controller.server.router
    browser = router.app.test_client()
    token, _ = pair(browser, router)

    def action(name, data=None, *, code=200, files=None):
        payload = {"request": uuid4().hex, **(data or {})}
        kwargs = {"json": payload} if files is None else {"data": {"data": json.dumps(payload), "files": files}}
        result = touch(browser, router, "/api/action/"+name, headers={"X-OP-CSRF": token}, **kwargs)
        assert result.status_code == code, result.get_data(as_text=True)
        return result.json

    def state(**options):
        return browser.get("/api/state", base_url=router.origin, query_string=options).json

    try:
        yield window, client, controller, router, browser, action, state
    finally:
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_shared_chat_history_branch_delete_and_guardian(mobile):
    window, client, controller, router, browser, action, state = mobile
    first = action("create", {"title": "Mobile", "model": "local", "persona": "official"})["chat"]
    nonce = uuid4().hex
    action("send", {"chat": first, "text": "Olá", "request": nonce})
    action("send", {"chat": first, "text": "Olá", "request": nonce})
    wait(lambda: len(window.database.list_messages(first)) == 2)
    messages = state(chat=first)["messages"]
    assert [m["content"] for m in messages] == ["Olá", client.reply]
    assert client.requests[0][0]["content"].startswith("OpenPersona Guardian")
    assert "Persona 67" in client.requests[0][0]["content"]
    assert client.reply.replace("**", "") in window.messages_edit.toPlainText()
    action("pin", {"chat": first, "message": messages[-1]["id"], "pinned": True})
    assert state(chat=first)["messages"][-1]["pinned"]
    edited = action("edit", {"chat": first, "message": messages[0]["id"], "text": "Outro texto"})["chat"]
    assert edited != first
    wait(lambda: len(window.database.list_messages(edited)) == 2)
    action("reset", {"chat": edited})
    assert state(chat=edited)["messages"][-1]["context_reset"]
    action("remove", {"chat": first, "message": messages[-1]["id"]})
    assert len(state(chat=first)["messages"]) == 1
    client.reply = "Eu vou te matar."
    action("send", {"chat": first, "text": "Pode responder?"})
    wait(lambda: controller.outcomes.get(first) == "blocked")
    assert len(state(chat=first)["messages"]) == 2
    assert window.database.guardian_statistics()["blocked"] == 1
    action("rename", {"chat": first, "title": "Novo título"})
    assert any(c["title"] == "Novo título" for c in state(q="título")["chats"])
    action("delete", {"chat": first})
    assert window.database.get_chat(first) is None
    assert window.database.get_chat(edited) is not None


def test_upload_persona_queue_desktop_updates_and_offline(mobile):
    window, client, controller, router, browser, action, state = mobile
    image = QImage(24, 24, QImage.Format.Format_RGB32)
    image.fill(QColor("cyan"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    png = bytes(buffer.data())
    with pytest.raises(Rejected):
        check_uploads([("spoof.png", b"not an image")])
    persona = action("persona", {"name":"Lan", "model":"local", "personality":"Curiosa",
                                 "behavior":"Respeitosa", "style":"Breve"},
                     files=[(BytesIO(png), "../../avatar.png")])["persona"]
    item = window.database.list_persona_templates()[0]
    assert item["id"] == persona and item["settings"]["mobile_profile"]["style"] == "Breve"
    first = action("create", {"title":"Com anexo","model":"local","persona":persona})["chat"]
    second = action("create", {"title":"Fila","model":"local"})["chat"]
    action("send", {"chat":first,"text":"Olhe"}, files=[
        (BytesIO(png),"../screen.png"), (BytesIO(b"texto conhecido"),"sample.txt"),
    ])
    action("send", {"chat":second,"text":"Pendente"})
    action("stop", {"chat":second})
    wait(lambda: controller.outcomes.get(first) == "ready")
    messages = state(chat=first)["messages"]
    assert messages[0]["images"] == 1 and "texto conhecido" in messages[0]["content"]
    route = f"/api/asset/message/{messages[0]['id']}/0"
    assert browser.get(route,base_url=router.origin).data == png
    assert browser.get(route.replace("/0","/4"),base_url=router.origin).status_code == 404
    removed_path = Path(json.loads(window.database.list_messages(first)[0]["image_paths"])[0])
    action("remove", {"chat":first,"message":messages[0]["id"]})
    assert not removed_path.exists()
    assert browser.get(route,base_url=router.origin).status_code == 404
    assert controller.outcomes[second] == "cancelled"
    old_revision = router.updates.revision
    window.database.add_message(second,"user","Do desktop")
    wait(lambda: router.updates.revision > old_revision)
    assert state(chat=second)["messages"][-1]["content"] == "Do desktop"
    client.fail = True
    action("send", {"chat":second,"text":"Ollama indisponível"})
    wait(lambda: controller.outcomes.get(second) == "failed")
    assert state(chat=second)["messages"][-1]["role"] == "user"


def test_chess_reuses_legal_move_engine(mobile):
    _, _, controller, _, _, action, state = mobile
    action("chess_new", {"model":"local"})
    action("chess_move", {"move":"e2e5"}, code=400)
    action("chess_move", {"move":"e2e4"})
    wait(lambda: not state()["game"]["waiting"])
    assert "4p3/4P3" in state()["game"]["fen"]


def test_real_https_and_update_reconnect(tmp_path):
    import http.client
    import shutil
    import ssl
    import subprocess

    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("OpenSSL is available for this transport test only")
    cert, key = tmp_path / "test.crt", tmp_path / "test.key"
    subprocess.run([
        openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
        "-keyout", str(key), "-out", str(cert),
    ], check=True, capture_output=True)
    server = MobileServer("127.0.0.1", 0, lambda *_: Reply({}), cert=str(cert), key=str(key))
    server.start()
    router = server.router
    context = ssl.create_default_context(cafile=str(cert))

    def connect():
        return http.client.HTTPSConnection("127.0.0.1", router.port, context=context, timeout=4)

    try:
        conn = connect()
        code = router.auth.new_code()
        conn.request("POST", "/api/pair", json.dumps({"name":"TLS phone","code":code}),
                     {"Origin":router.origin,"Content-Type":"application/json"})
        response = conn.getresponse()
        assert response.status == 200
        pair_cookie = response.getheader("Set-Cookie").split(";")[0]
        response.read()
        conn.close()
        router.auth.approve(router.auth.devices()[0][0].id, True)
        conn = connect()
        conn.request("POST","/api/claim","{}",{"Origin":router.origin,"Cookie":pair_cookie})
        response = conn.getresponse()
        cookies = [v for k,v in response.getheaders() if k.lower()=="set-cookie"]
        session_header = next(v for v in cookies if v.startswith("op_mobile="))
        assert "Secure" in session_header and response.status == 200
        assert json.loads(response.read())["state"] == "ready"
        conn.close()
        session_cookie = session_header.split(";")[0]
        previous = router.updates.revision
        router.updates.changed()
        conn = connect()
        conn.request("GET",f"/api/updates?since={previous}",headers={"Cookie":session_cookie})
        response = conn.getresponse()
        assert response.status == 200 and json.loads(response.read())["revision"] > previous
        conn.close()
    finally:
        server.stop()


def test_simultaneous_http_retries_share_one_sqlite_write(mobile):
    from concurrent.futures import ThreadPoolExecutor
    from urllib.request import Request

    window, _, controller, router, browser, action, _ = mobile
    chat = action("create", {"model":"local"})["chat"]
    cookie = browser.get_cookie("op_mobile", domain=router.host).value
    csrf = browser.get("/api/session", base_url=router.origin).json["csrf"]
    body = json.dumps({"chat":chat,"text":"Uma única vez","request":uuid4().hex}).encode()

    def submit():
        req = Request(router.origin+"/api/action/send", data=body, headers={
            "Origin":router.origin,"X-OP-CSRF":csrf,"Cookie":"op_mobile="+cookie,"Content-Type":"application/json",
        })
        with urlopen(req,timeout=6) as response:
            return json.loads(response.read())

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.submit(submit), executor.submit(submit)
        wait(lambda: first.done() and second.done())
        assert first.result() == second.result() == {"chat":chat}
    wait(lambda: controller.outcomes.get(chat) == "ready")
    assert [row["role"] for row in window.database.list_messages(chat)] == ["user","assistant"]


def test_active_wifi_precedes_vpn_and_loopback_and_excludes_disconnected_bridge():
    from types import SimpleNamespace
    from PySide6.QtNetwork import QHostAddress, QNetworkInterface
    from chat_local.mobile.dialog import private_interfaces

    flags = QNetworkInterface.InterfaceFlag
    kinds = QNetworkInterface.InterfaceType
    active = flags.IsUp | flags.IsRunning

    def interface(address, kind, state=active, name=""):
        return SimpleNamespace(
            flags=lambda: state,
            type=lambda: kind,
            humanReadableName=lambda: name,
            addressEntries=lambda: [SimpleNamespace(ip=lambda: QHostAddress(address))],
        )

    assert private_interfaces([
        interface("192.168.122.1", kinds.Ethernet, flags.IsUp),
        interface("127.0.0.1", kinds.Loopback),
        interface("100.85.1.2", kinds.Virtual, name="Tailscale"),
        interface("192.168.50.42", kinds.Wifi),
        interface("8.8.8.8", kinds.Ethernet),
    ]) == [
        ("192.168.50.42", "Wi-Fi"),
        ("100.85.1.2", "Tailscale"),
        ("127.0.0.1", "Somente neste computador"),
    ]
