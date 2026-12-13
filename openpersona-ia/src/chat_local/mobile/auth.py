"""Volatile credentials and device approval for the local Mobile server."""

from collections import deque
from dataclasses import dataclass
import hashlib
import hmac
import secrets
from threading import RLock
from time import monotonic


PAIR_TTL = 180
SESSION_TTL = 8 * 3600
MAX_DEVICES = 8


@dataclass
class Approval:
    id: str
    name: str
    address: str
    expires: float
    approved: bool = False


@dataclass
class Session:
    id: str
    name: str
    address: str
    expires: float
    active: float


class MobileAuth:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.key = secrets.token_bytes(32)
        self.lock = RLock()
        self.code = None
        self.code_expires = 0.
        self.attempts = deque(maxlen=80)
        self.pending = {}
        self.sessions = {}
        self.requests = {}

    def digest(self, value):
        return hmac.digest(self.key, value.encode(), hashlib.sha256)

    def new_code(self):
        with self.lock:
            code = f"{secrets.randbelow(100_000_000):08d}"
            self.code = self.digest(code)
            self.code_expires = self.clock() + PAIR_TTL
            return code

    def prune(self):
        now = self.clock()
        for records in (self.pending, self.sessions):
            expired = [key for key, device in records.items() if device.expires <= now]
            for key in expired:
                device = records.pop(key)
                self.requests.pop(device.id, None)

    def ask(self, code, name, address):
        with self.lock:
            self.prune()
            now = self.clock()
            while self.attempts and self.attempts[0][0] < now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 40 or sum(ip == address for _, ip in self.attempts) >= 6:
                return "rate", None
            self.attempts.append((now, address))
            valid = self.code and now < self.code_expires and hmac.compare_digest(self.digest(code), self.code)
            if not valid:
                return "code", None
            if len(self.pending) >= MAX_DEVICES or len(self.sessions) >= MAX_DEVICES:
                return "capacity", None
            self.code = None
            ticket = secrets.token_urlsafe(32)
            self.pending[self.digest(ticket)] = Approval(secrets.token_hex(8), name, address, now + PAIR_TTL)
            return "waiting", ticket

    def approve(self, device_id, allow):
        with self.lock:
            self.prune()
            for key, request in list(self.pending.items()):
                if request.id == device_id:
                    if allow:
                        request.approved = True
                    else:
                        del self.pending[key]
                    return True
            return False

    def claim(self, ticket, address):
        with self.lock:
            self.prune()
            key = self.digest(ticket)
            request = self.pending.get(key)
            if request is None or request.address != address:
                return "expired", None
            if not request.approved:
                return "waiting", None
            if len(self.sessions) >= MAX_DEVICES:
                return "capacity", None
            self.pending.pop(key)
            token = secrets.token_urlsafe(32)
            now = self.clock()
            self.sessions[self.digest(token)] = Session(request.id, request.name, address, now + SESSION_TTL, now)
            return "ready", token

    def session(self, token):
        if not token or len(token) > 100:
            return None
        with self.lock:
            self.prune()
            device = self.sessions.get(self.digest(token))
            if device:
                device.active = self.clock()
            return device

    def csrf(self, token):
        return self.digest("csrf:" + token).hex()

    def revoke(self, device_id):
        with self.lock:
            for key, device in list(self.sessions.items()):
                if device.id == device_id:
                    del self.sessions[key]
                    self.requests.pop(device_id, None)
                    return

    def permit_action(self, device_id):
        with self.lock:
            if not any(session.id == device_id for session in self.sessions.values()):
                return False
            used = self.requests.setdefault(device_id, deque())
            now = self.clock()
            while used and used[0] <= now - 60:
                used.popleft()
            if len(used) >= 75:
                return False
            used.append(now)
            return True

    def devices(self):
        with self.lock:
            self.prune()
            return (list(self.pending.values()), list(self.sessions.values()))

    def clear(self):
        with self.lock:
            self.code = None
            self.pending.clear()
            self.sessions.clear()
            self.requests.clear()
