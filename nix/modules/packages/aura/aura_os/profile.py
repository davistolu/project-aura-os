"""Everything AURA knows about you.

One JSON file in your home folder, readable only by you. It leaves this machine only
if you connect the assistant to Claude, which then sees what is in it.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

ACCENT = "#2fbf9b"
TEXT_FIELDS = {"name": 60, "about": 400, "note": 20000}
DEFAULTS = {
    "name": "", "about": "", "interests": [], "accent": ACCENT, "mode": "dark",
    "day_starts": "09:00", "day_ends": "17:00", "pins": [], "tasks": [],
    "note": "", "memories": [], "setup_done": False,
    # The assistant: which model thinks ("local" or "claude"), whether it acts on its own
    # ("act") or checks first ("ask"), and what it does for you every day.
    "brain": "local", "freedom": "act", "routines": [],
}
CHOICES = {"mode": ("dark", "light"), "brain": ("local", "claude"), "freedom": ("act", "ask")}


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "aura" / "profile.json"


def account_name() -> str:
    """The full name given to the installer, or the login name."""
    try:
        import pwd
        entry = pwd.getpwuid(os.getuid())
        return entry.pw_gecos.split(",")[0].strip() or entry.pw_name
    except (ImportError, KeyError):
        return getpass.getuser()


def _clean(key: str, value):
    if key in TEXT_FIELDS:
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        value = value if key == "note" else value.strip()
        return value[:TEXT_FIELDS[key]]
    if key == "accent":
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("accent must look like #2fbf9b")
        return value.lower()
    if key in CHOICES:
        if value not in CHOICES[key]:
            raise ValueError(f"{key} must be {' or '.join(CHOICES[key])}")
        return value
    if key in ("day_starts", "day_ends"):
        if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError(f"{key} must look like 09:00")
        return value
    if key in ("interests", "pins"):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{key} must be a list of text")
        return list(dict.fromkeys(v.strip()[:200] for v in value if v.strip()))[:24]
    if key == "setup_done":
        return bool(value)
    raise ValueError(f"unknown setting: {key}")


class Profile:
    def __init__(self, path: Path | None = None):
        self.path = path or default_path()
        self.load()

    def _stamp(self) -> int:
        try:
            return self.path.stat().st_mtime_ns
        except FileNotFoundError:
            return 0

    def refresh(self) -> None:
        """Pick up what the terminal or a routine saved since we last looked."""
        if self._stamp() != self.stamp:
            self.load()

    def load(self) -> None:
        self.data = json.loads(json.dumps(DEFAULTS))
        self.stamp = self._stamp()
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            saved = {}
        except ValueError:
            # Never overwrite a damaged profile: set it aside so it can be recovered.
            os.replace(self.path, self.path.with_suffix(".damaged.json"))
            saved = {}
        self.data.update({k: v for k, v in saved.items() if k in DEFAULTS})
        if not self.data["name"]:
            self.data["name"] = account_name()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(self.path.name + ".new")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(self.data, file, indent=2, ensure_ascii=False)
        os.replace(temporary, self.path)
        self.stamp = self._stamp()

    def update(self, changes: dict) -> None:
        cleaned = {key: _clean(key, value) for key, value in changes.items()}
        self.data.update(cleaned)
        self.save()

    def _add(self, kind: str, text: str, **extra) -> dict:
        text = text.strip()[:500]
        if not text:
            raise ValueError("nothing to save")
        item = {"id": uuid.uuid4().hex[:8], "text": text, **extra}
        self.data[kind].append(item)
        self.save()
        return item

    def _remove(self, kind: str, item_id: str) -> bool:
        kept = [item for item in self.data[kind] if item["id"] != item_id]
        found = len(kept) != len(self.data[kind])
        self.data[kind] = kept
        self.save()
        return found

    def add_task(self, text: str) -> dict:
        return self._add("tasks", text, done=False)

    def set_task(self, item_id: str, done: bool) -> bool:
        for task in self.data["tasks"]:
            if task["id"] == item_id:
                task["done"] = bool(done)
                self.save()
                return True
        return False

    def remove_task(self, item_id: str) -> bool:
        return self._remove("tasks", item_id)

    def remember(self, text: str) -> dict:
        return self._add("memories", text, at=datetime.now().isoformat(timespec="minutes"))

    def forget(self, item_id: str) -> bool:
        return self._remove("memories", item_id)

    def add_routine(self, text: str, at: str, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        at = _clean("day_starts", at)
        # If that time has already passed today, it starts tomorrow.
        done = now.date().isoformat() if at <= now.strftime("%H:%M") else ""
        return self._add("routines", text, at=at, last=done)

    def remove_routine(self, item_id: str) -> bool:
        return self._remove("routines", item_id)

    def due_routines(self, now: datetime | None = None) -> list[dict]:
        """What should run now. Each is marked as done for today, so a failure cannot repeat all day."""
        now = now or datetime.now()
        today, clock = now.date().isoformat(), now.strftime("%H:%M")
        due = [r for r in self.data["routines"] if r["last"] != today and r["at"] <= clock]
        for routine in due:
            routine["last"] = today
        if due:
            self.save()
        return due

    def first_name(self) -> str:
        return self.data["name"].split()[0] if self.data["name"].strip() else ""

    def greeting(self, now: datetime | None = None) -> str:
        hour = (now or datetime.now()).hour
        part = "Good morning" if 5 <= hour < 12 else "Good afternoon" if 12 <= hour < 18 else "Good evening"
        name = self.first_name()
        return f"{part}, {name}" if name else part

    def day_line(self, now: datetime | None = None) -> str:
        """One plain sentence about where you are in your own day."""
        now = now or datetime.now()
        clock = now.strftime("%H:%M")
        left = sum(not task["done"] for task in self.data["tasks"])
        todo = "Nothing on your list" if not left else f"{left} thing{'s' if left != 1 else ''} on your list"
        start, end = self.data["day_starts"], self.data["day_ends"]
        if start >= end:  # a night schedule has no simple before/after
            return f"{todo}."
        if clock < start:
            return f"{todo}. Your day starts at {start}."
        if clock < end:
            return f"{todo}. Your day wraps up at {end}."
        return f"{todo}. Your day is done."

    def describe(self) -> str:
        """What the assistant is told about you."""
        lines = [f"Name: {self.data['name']}"]
        if self.data["about"]:
            lines.append(f"About them: {self.data['about']}")
        if self.data["interests"]:
            lines.append(f"Interests: {', '.join(self.data['interests'])}")
        lines.append(f"Their day runs {self.data['day_starts']} to {self.data['day_ends']}")
        open_tasks = [task["text"] for task in self.data["tasks"] if not task["done"]]
        if open_tasks:
            lines.append(f"Open tasks: {'; '.join(open_tasks[:20])}")
        lines += [f"They asked you to remember: {m['text']}" for m in self.data["memories"][-40:]]
        return "\n".join(lines)
