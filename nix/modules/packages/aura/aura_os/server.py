"""AURA Home's private backend.

It listens only on this machine, on a random port, and answers only the window that
was given its one-time key. System changes go through pkexec, so they always ask for
your password; this server itself has no special rights.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import subprocess
import tempfile
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import apps, assistant, features, look, vpn
from .agent import Agent, Desk, Log
from .cli import SELF
from .profile import Profile
from .system import Machine, doctor
from .tools import ToolError

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}
SYSTEM_ACTIONS = {"update": ["update"], "rollback": ["rollback"], "clean": ["clean"], "repair-boot": ["repair-boot"]}


class Job:
    """One system change at a time, with its live output."""

    def __init__(self, elevate: tuple[str, ...] = ("pkexec",)):
        self.elevate = elevate
        self.lock = threading.Lock()
        self.name, self.lines, self.code, self.running = None, [], None, False

    def start(self, name: str, arguments: list[str], cleanup=None) -> bool:
        """`cleanup` runs once the job ends. It does not run if the job could not start."""
        if not self._claim(name):
            return False
        threading.Thread(target=self._work, args=(arguments, cleanup), daemon=True).start()
        return True

    def _claim(self, name: str) -> bool:
        with self.lock:
            if self.running:
                return False
            self.name, self.lines, self.code, self.running = name, [], None, True
            return True

    def _work(self, arguments: list[str], cleanup=None) -> tuple[int, list[str]]:
        command, lines = [*self.elevate, SELF, *arguments], self.lines
        code = 127
        try:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, text=True, errors="replace") as process:
                for line in process.stdout:
                    lines.append(line.rstrip())
                    del lines[:-400]
            code = process.returncode
        except OSError as error:
            lines.append(str(error))
        if cleanup:
            cleanup()
        with self.lock:
            self.code, self.running = code, False
        return code, lines

    def run(self, arguments: list[str]) -> str:
        """Make a change and wait for it, for the assistant."""
        if not self._claim("assistant"):
            raise ToolError("Another system change is still running.")
        code, lines = self._work(arguments)
        tail = "\n".join(lines[-25:])
        if code:
            raise ToolError(f"It did not finish (code {code}).\n{tail}")
        return f"Finished.\n{tail}"

    def state(self) -> dict:
        return {"name": self.name, "running": self.running, "code": self.code, "log": self.lines[-200:]}


class Home(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, profile: Profile | None = None, port: int = 0, machine: Machine | None = None,
                 elevate: tuple[str, ...] = ("pkexec",), log: Path | None = None):
        super().__init__(("127.0.0.1", port), Handler)
        self.key = secrets.token_urlsafe(32)
        self.profile = profile or Profile()
        self.profile_lock = threading.Lock()
        self.machine = machine or Machine()
        self.job = Job(elevate)
        self.log = Log(log)
        self.desk = Desk(lambda **how: Agent(self.profile, self.machine, self.job.run, log=self.log,
                                             lock=self.profile_lock, **how))

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/?key={self.key}"

    def me(self) -> dict:
        p = self.profile
        p.refresh()
        return {**p.data, "claude_key": assistant.key_path().exists(), "first_name": p.first_name(), "greeting": p.greeting(), "day_line": p.day_line()}

    # Each action takes the request body and returns something JSON can hold.
    def do(self, action: str, body: dict):
        p = self.profile
        p.refresh()
        if action == "profile":
            p.update(body)
        elif action == "task-add":
            p.add_task(str(body["text"]))
        elif action == "task-set":
            p.set_task(str(body["id"]), bool(body["done"]))
        elif action == "task-remove":
            p.remove_task(str(body["id"]))
        elif action == "remember":
            p.remember(str(body["text"]))
        elif action == "forget":
            p.forget(str(body["id"]))
        elif action == "routine-add":
            p.add_routine(str(body["text"]), str(body["at"]))
        elif action == "routine-remove":
            p.remove_routine(str(body["id"]))
        elif action == "claude-connect":
            if str(body["key"]).strip():
                assistant.save_key(str(body["key"]))
            p.update({"brain": "claude"})
        elif action == "claude-disconnect":
            assistant.forget_key()
            p.update({"brain": "local"})
        else:
            raise KeyError(action)
        return self.me()


class Handler(BaseHTTPRequestHandler):
    server: Home
    # Keep connections open: closing right after a large answer can cut it off on the way.
    protocol_version = "HTTP/1.1"
    timeout = 60  # seconds an idle connection may stay

    def log_message(self, *args) -> None:
        pass

    def _send(self, body: bytes, kind: str, status: int = 200, **headers) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(json.dumps(data).encode(), "application/json", status)

    def _allowed(self) -> bool:
        # The Host check stops a website from reaching this server through DNS tricks.
        cookies = dict(c.strip().partition("=")[::2] for c in self.headers.get("Cookie", "").split(";"))
        key = cookies.get(f"aura{self.server.server_port}", "")
        return (self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and hmac.compare_digest(key.encode(), self.server.key.encode()))

    def do_GET(self) -> None:
        url = urlparse(self.path)
        offered = parse_qs(url.query).get("key", [""])[0]
        if url.path == "/" and offered:
            if not hmac.compare_digest(offered.encode(), self.server.key.encode()):
                return self._json({"error": "wrong key"}, HTTPStatus.FORBIDDEN)
            cookie = f"aura{self.server.server_port}={self.server.key}; HttpOnly; SameSite=Strict; Path=/"
            return self._send(b"", "text/plain", HTTPStatus.SEE_OTHER, Location="/", Set_Cookie=cookie)
        if not self._allowed():
            return self._json({"error": "not allowed"}, HTTPStatus.FORBIDDEN)
        if url.path == "/wallpaper":
            with self.server.profile_lock:
                image = look.personal_wallpaper(self.server.profile).read_bytes()
            return self._send(image, "image/jpeg")
        reads = {
            "/api/me": self._me,
            "/api/system": self.server.machine.snapshot,
            "/api/doctor": lambda: doctor(self.server.machine),
            "/api/apps": lambda: sorted(({"id": a["id"], "name": a["name"]} for a in apps.installed().values()),
                                        key=lambda a: a["name"].lower()),
            "/api/recent": apps.recent,
            "/api/job": self.server.job.state,
            "/api/vpn": vpn.status,
            "/api/agent": self.server.desk.state,
            "/api/log": self.server.log.recent,
            "/api/features": lambda: [
                {"id": k, "title": t, "description": d, "on": features.load()[k]}
                for k, (t, d, _) in features.FEATURES.items()],
        }
        if url.path in reads:
            return self._json(reads[url.path]())
        file = WEB / ("index.html" if url.path == "/" else url.path.lstrip("/"))
        if file.parent != WEB or not file.is_file():
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        self._send(file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

    def _me(self) -> dict:
        with self.server.profile_lock:
            return self.server.me()

    def do_POST(self) -> None:
        if not self._allowed() or self.headers.get("Content-Type") != "application/json":
            self.close_connection = True  # what they sent is left unread, so nothing may follow it
            return self._json({"error": "not allowed"}, HTTPStatus.FORBIDDEN)
        action = urlparse(self.path).path.removeprefix("/api/")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > 200_000:
                self.close_connection = True
                return self._json({"error": "too large"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            body = json.loads(self.rfile.read(length) or b"{}")
            self._json(self._act(action, body))
        except KeyError as error:
            self._json({"error": f"unknown or missing: {error.args[0]}"}, HTTPStatus.BAD_REQUEST)
        except ValueError as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except (assistant.Unavailable, vpn.VpnError) as error:
            self._json({"error": str(error)}, HTTPStatus.SERVICE_UNAVAILABLE)

    def _act(self, action: str, body: dict):
        home = self.server
        if action == "ask":
            return {"started": home.desk.start(str(body["goal"]))}
        if action == "decide":
            return {"ok": home.desk.decide(str(body["id"]), body["yes"] is True)}
        if action == "stop":
            home.desk.stop()
            return {"ok": True}
        if action == "launch":
            return {"ok": apps.launch(str(body["id"]))}
        if action == "open":
            return {"ok": apps.open_file(str(body["path"]))}
        if action == "look":
            with home.profile_lock:
                return {"problems": look.apply(home.profile)}
        if action == "feature":
            name, on = body["id"], bool(body["on"])
            if name not in features.FEATURES:
                raise KeyError(name)
            return {"started": home.job.start(f"feature:{name}", ["enable" if on else "disable", name])}
        if action == "system":
            return {"started": home.job.start(body["name"], SYSTEM_ACTIONS[body["name"]])}
        if action == "vpn-import":
            return {"started": self._import_vpn(vpn.clean_name(str(body["name"])), str(body["text"]))}
        if action == "vpn":
            name = vpn.clean_name(str(body["name"]))
            if body["do"] == "on":
                vpn.up(name)
            elif body["do"] == "off":
                vpn.down(name)
            elif body["do"] in ("lock", "remove"):
                return {"started": home.job.start("vpn", ["vpn", body["do"], name])}
            elif body["do"] == "unlock":
                return {"started": home.job.start("vpn", ["vpn", "unlock"])}
            else:
                raise KeyError("do")
            return vpn.status()
        with home.profile_lock:
            return home.do(action, body)

    def _import_vpn(self, name: str, text: str) -> bool:
        vpn.prepare(text, lookup=lambda host: "192.0.2.1")  # reject bad files before asking for a password
        # The file holds a private key: only this user can read it, in memory, until the import ends.
        descriptor, path = tempfile.mkstemp(suffix=".conf", dir=os.environ.get("XDG_RUNTIME_DIR"))
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        cleanup = Path(path).unlink
        started = self.server.job.start("vpn", ["vpn", "import", path, "--name", name], cleanup)
        if not started:
            cleanup()
        return started
