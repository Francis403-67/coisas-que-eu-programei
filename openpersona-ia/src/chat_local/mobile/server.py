"""HTTP boundary for the explicitly enabled private-network server."""

from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from pathlib import Path
import hmac
import re
import ssl
from threading import BoundedSemaphore, Condition, Lock, Thread

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.serving import ThreadedWSGIServer, WSGIRequestHandler

from chat_local.mascot_model import PORTRAIT_PATH
from chat_local.mobile.auth import MobileAuth, PAIR_TTL, SESSION_TTL


WEB_ROOT = Path(__file__).with_name("web")
PRIVATE = tuple(ip_network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                                     "127.0.0.0/8", "100.64.0.0/10"))
SESSION_COOKIE = "op_mobile"
PAIR_COOKIE = "op_pair"
MAX_REQUEST = 12 * 1024 * 1024


def private_address(value):
    try:
        address = ip_address(value)
        return address.version == 4 and any(address in network for network in PRIVATE)
    except ValueError:
        return False


class QuietHandler(WSGIRequestHandler):
    def log(self, *args, **kwargs):
        pass


class PrivateWSGI(ThreadedWSGIServer):
    def __init__(self, address, port, app, context):
        self.slots = BoundedSemaphore(24)
        super().__init__(address, port, app, QuietHandler)
        if context:
            self.socket = context.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)
            self.ssl_context = context

    def get_request(self):
        stream, address = super().get_request()
        stream.settimeout(8)
        return stream, address

    def verify_request(self, _stream, address):
        return private_address(address[0])

    def process_request(self, stream, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(stream)
            return
        try:
            super().process_request(stream, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, stream, address):
        try:
            super().process_request_thread(stream, address)
        finally:
            self.slots.release()

    def handle_error(self, _request, _address):
        pass


class Updates:
    def __init__(self):
        self.condition = Condition()
        self.revision = 1
        self.closed = False

    def changed(self):
        with self.condition:
            self.revision += 1
            self.condition.notify_all()

    def wait(self, revision):
        with self.condition:
            self.condition.wait_for(lambda: self.revision != revision or self.closed, timeout=23)
            return self.revision

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()


@dataclass(frozen=True)
class Reply:
    data: object
    status: int = 200
    mime: str | None = None


class MobileRouter:
    def __init__(self, host, port, tls, dispatch):
        self.host = host
        self.port = port
        self.tls = tls
        self.dispatch = dispatch
        self.auth = MobileAuth()
        self.updates = Updates()
        self.poll_slots = BoundedSemaphore(10)
        self.polling = set()
        self.poll_lock = Lock()
        self.app = Flask(__name__, static_folder=None)
        self.app.config.update(MAX_CONTENT_LENGTH=MAX_REQUEST, MAX_FORM_MEMORY_SIZE=200_000,
                               MAX_FORM_PARTS=12, PROPAGATE_EXCEPTIONS=False)
        self.app.logger.disabled = True
        self.register_routes()

    @property
    def authority(self):
        return f"{self.host}:{self.port}"

    @property
    def origin(self):
        return ("https://" if self.tls else "http://") + self.authority

    def register_routes(self):
        app = self.app

        @app.before_request
        def verify_origin():
            if self.updates.closed:
                return {"error": "offline"}, 503
            if request.host.lower() != self.authority or not private_address(request.remote_addr or ""):
                return {"error": "origin"}, 403
            fetch_site = request.headers.get("Sec-Fetch-Site", "")
            if request.path.startswith("/api/") and fetch_site in ("cross-site", "same-site"):
                return {"error": "origin"}, 403
            if request.method not in ("GET", "HEAD") and request.headers.get("Origin") != self.origin:
                return {"error": "origin"}, 403
            if request.headers.get("Transfer-Encoding"):
                return {"error": "invalid"}, 400
            return None

        @app.after_request
        def headers(response):
            response.headers.update({
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                                           "img-src 'self'; connect-src 'self'; manifest-src 'self'; "
                                           "worker-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
            })
            return response

        @app.errorhandler(400)
        @app.errorhandler(413)
        @app.errorhandler(500)
        def request_failure(error):
            return {"error": "too_large" if error.code == 413 else "invalid" if error.code == 400 else "failed"}, error.code

        @app.get("/")
        def home():
            return send_from_directory(WEB_ROOT, "index.html")

        @app.get("/web/<asset>")
        def assets(asset):
            if asset == "persona67.png":
                return send_from_directory(PORTRAIT_PATH.parent, PORTRAIT_PATH.name)
            if asset in {"app.js", "style.css", "manifest.webmanifest", "icon-192.png", "icon-512.png"}:
                return send_from_directory(WEB_ROOT, asset)
            return "", 404

        @app.get("/sw.js")
        def worker():
            return send_from_directory(WEB_ROOT, "sw.js", mimetype="application/javascript")

        @app.post("/api/pair")
        def pair():
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return {"error": "invalid"}, 400
            code, label = data.get("code"), data.get("name")
            if not isinstance(code, str) or not re.fullmatch("[0-9]{8}", code):
                return {"error": "invalid"}, 400
            address = request.remote_addr
            label = label.strip()[:55] if isinstance(label, str) else ""
            label = "".join(char for char in label if char.isprintable()) or address
            state, ticket = self.auth.ask(code, label, address)
            if not ticket:
                return {"error": state}, 429 if state in ("rate", "capacity") else 403
            response = jsonify(state=state)
            self.cookie(response, PAIR_COOKIE, ticket, PAIR_TTL)
            return response

        @app.post("/api/claim")
        def claim():
            ticket = request.cookies.get(PAIR_COOKIE, "")
            state, token = self.auth.claim(ticket[:100], request.remote_addr)
            response = jsonify(state=state)
            if token:
                self.cookie(response, SESSION_COOKIE, token, SESSION_TTL)
                self.cookie(response, PAIR_COOKIE, "", 0)
            return response

        @app.get("/api/session")
        def session():
            token = request.cookies.get(SESSION_COOKIE, "")
            session = self.auth.session(token)
            if session is None:
                return {"error": "auth"}, 401
            return {"csrf": self.auth.csrf(token), "revision": self.updates.revision}

        @app.post("/api/logout")
        def logout():
            session, error = self.authorize(csrf=True)
            if error:
                return error
            self.auth.revoke(session.id)
            self.updates.changed()
            response = jsonify(ok=True)
            self.cookie(response, SESSION_COOKIE, "", 0)
            return response

        @app.get("/api/updates")
        def updates():
            session, error = self.authorize()
            if error:
                return error
            revision = request.args.get("since", 0, type=int)
            with self.poll_lock:
                if session.id in self.polling or not self.poll_slots.acquire(blocking=False):
                    return {"error": "rate"}, 429
                self.polling.add(session.id)
            try:
                current = self.updates.wait(revision)
                if not self.auth.session(request.cookies.get(SESSION_COOKIE, "")):
                    return {"error": "auth"}, 401
                return {"revision": current}
            finally:
                with self.poll_lock:
                    self.polling.remove(session.id)
                    self.poll_slots.release()

        @app.get("/api/state")
        def state():
            session, error = self.authorize()
            return error or self.respond(session, "state", request.args.to_dict(), [])

        @app.get("/api/asset/<kind>/<int:identity>/<int:index>")
        def asset(kind, identity, index):
            session, error = self.authorize()
            return error or self.respond(session, "asset", {"kind": kind, "id": identity, "index": index}, [])

        @app.post("/api/action/<action>")
        def execute(action):
            session, error = self.authorize(csrf=True)
            if error:
                return error
            if not self.auth.permit_action(session.id):
                return {"error": "rate"}, 429
            files = []
            if request.mimetype == "multipart/form-data":
                if action not in ("send", "persona"):
                    return {"error": "invalid"}, 400
                import json
                try:
                    data = json.loads(request.form.get("data", ""))
                except (ValueError, RecursionError):
                    return {"error": "invalid"}, 400
                streams = request.files.getlist("files")
                if len(streams) > (1 if action == "persona" else 4):
                    return {"error": "too_large"}, 413
                for stream in streams:
                    payload = stream.read(4 * 1024 * 1024 + 1)
                    if len(payload) > 4 * 1024 * 1024:
                        return {"error": "too_large"}, 413
                    files.append((stream.filename or "", payload))
            else:
                data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return {"error": "invalid"}, 400
            return self.respond(session, action, data, files)

    def authorize(self, csrf=False):
        token = request.cookies.get(SESSION_COOKIE, "")
        session = self.auth.session(token)
        if not session:
            return None, ({"error": "auth"}, 401)
        if csrf:
            csrf_token = request.headers.get("X-OP-CSRF", "")
            if not re.fullmatch("[a-f0-9]{64}", csrf_token) or not hmac.compare_digest(self.auth.csrf(token), csrf_token):
                return None, ({"error": "csrf"}, 403)
        return session, None

    def cookie(self, response, name, token, ttl):
        response.set_cookie(name, token, max_age=ttl, httponly=True, secure=self.tls, samesite="Strict", path="/")

    def respond(self, session, action, values, files):
        reply = self.dispatch(session.id, action, values, files)
        if reply.mime:
            return Response(reply.data, status=reply.status, mimetype=reply.mime)
        return jsonify(reply.data), reply.status


class MobileServer:
    def __init__(self, address, port, dispatch, *, hostname="", cert="", key="", allow_http=False):
        if not private_address(address) or type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("private address required")
        hostname = hostname.strip().lower() or address
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", hostname) or ".." in hostname:
            raise ValueError("invalid access hostname")
        context = None
        if cert and key:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(cert, key, password=lambda: "")
        elif not allow_http or cert or key:
            raise ValueError("TLS required")
        self.router = MobileRouter(hostname, port, context is not None, dispatch)
        # Werkzeug's constructor calls sys.exit on bind failures.
        try:
            self.httpd = PrivateWSGI(address, port, self.router.app, context)
        except SystemExit as exc:
            raise OSError("bind failed") from exc
        self.router.port = self.httpd.server_port
        self.thread = Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": .12},
                             name="OpenPersona Mobile", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.router.updates.close()
        self.router.auth.clear()
        if self.thread.is_alive():
            self.httpd.shutdown()
            self.thread.join()
        self.httpd.server_close()
