"""What the assistant can do, and what each thing needs from you first.

Every tool says how careful to be, judged from the exact arguments and never from what
the model claims about them:

  LOOK   reads something; runs on its own
  ACT    changes something you can easily undo; runs on its own unless you chose "ask first"
  ASK    could lose data, spend trust or change the system; always waits for your yes

There is no tool for sending messages or spending money, on purpose.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urldefrag, urlparse

from . import apps, features, look, vpn, web_access
from .profile import Profile
from .system import Machine, doctor

LOOK, ACT, ASK = "look", "act", "ask"
RUNS = {".desktop", ".exe", ".msi", ".bat", ".cmd", ".sh", ".bash", ".py", ".pl", ".rb", ".js", ".jar",
        ".appimage", ".run", ".flatpakref", ".nix", ".service", ".vbs", ".ps1", ".lnk"}
SYSTEM_ACTIONS = ("update", "clean", "rollback", "enable", "disable")


class ToolError(Exception):
    """Something the model should be told about, so that it can try another way."""


def visible(text: str) -> str:
    """Show hidden characters, so what you approve is exactly what runs."""
    return "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}" for c in text)


@dataclass
class Context:
    profile: Profile
    machine: Machine
    system: Callable[[list[str]], str]  # runs an `aura` command as administrator
    goal: str = ""
    home: Path = field(default_factory=lambda: Path.home())
    pages: set[str] = field(default_factory=set)  # addresses the assistant came across honestly
    read_files: bool = False
    read_web: bool = False

    def place(self, given: str) -> Path:
        """A path in your home folder. Hidden files hold keys and settings, so they are out of reach."""
        text = given.strip()
        path = Path(self.home, text[2:] if text.startswith("~/") else "" if text == "~" else text).resolve()
        home = self.home.resolve()
        if not path.is_relative_to(home):
            raise ToolError("Only files in the home folder can be used.")
        if any(part.startswith(".") for part in path.relative_to(home).parts):
            raise ToolError("Hidden files and folders are off limits.")
        return path

    def show(self, path: Path) -> str:
        inside = path.relative_to(self.home.resolve()).as_posix()
        return "~" if inside == "." else f"~/{inside}"

    def knows(self, url: str) -> bool:
        """Whether this address came from you or from something already read.

        An address the model makes up could carry your information out inside it.
        """
        plain = urldefrag(url)[0].rstrip("/")
        if plain in self.pages or plain in {u.rstrip("/.,;)") for u in re.findall(r"https?://\S+", self.goal)}:
            return True
        parts = urlparse(url)
        named = re.findall(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", self.goal.lower())
        return parts.hostname in named and parts.path in ("", "/") and not parts.query and "@" not in parts.netloc

    def learn(self, urls) -> None:
        self.pages.update(urldefrag(u)[0].rstrip("/") for u in urls)


def is_url(target: str) -> bool:
    return re.match(r"[a-z][a-z0-9+.-]+:", target.strip(), re.I) is not None


def _run(command: list[str], **options) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, **options)
    except FileNotFoundError as error:
        raise ToolError(f"{command[0]} is not installed.") from error


# Reading

def computer_status(c: Context) -> str:
    s = c.machine.snapshot()
    lines = [f"{k}: {s[k]}" for k in ("os", "kernel", "cpu", "memory", "disk", "battery", "reboot_needed")]
    lines += [f"{r['name']}: {r['state']}, {r['detail']}" for r in doctor(c.machine)]
    on = features.load()
    lines.append("Features: " + ", ".join(f"{name} {'on' if on[name] else 'off'}" for name in features.FEATURES))
    try:
        lines.append("VPNs: " + (", ".join(f"{v['name']} {'on' if v['connected'] else 'off'}"
                                           for v in vpn.status()["connections"]) or "none"))
    except (vpn.VpnError, OSError):
        pass
    return "\n".join(lines)


def list_apps(c: Context) -> str:
    return "\n".join(sorted(a["name"] for a in apps.installed().values())) or "No apps were found."


def list_files(c: Context, folder: str) -> str:
    path = c.place(folder)
    if not path.is_dir():
        raise ToolError(f"{c.show(path)} is not a folder.")
    c.read_files = True
    rows = []
    for item in sorted(path.iterdir(), key=lambda i: i.name.lower()):
        if item.name.startswith("."):
            continue
        try:
            info = item.stat()
        except OSError:
            continue
        day = datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d")
        rows.append(f"{item.name}/" if item.is_dir() else f"{item.name}  ({info.st_size} bytes, {day})")
    more = f"\n…and {len(rows) - 200} more" if len(rows) > 200 else ""
    return ("\n".join(rows[:200]) or "The folder is empty.") + more


def find_files(c: Context, words: str) -> str:
    wanted = words.lower().split()
    if not wanted:
        raise ToolError("Say what to look for.")
    c.read_files = True
    found, home = [], c.home.resolve()
    for folder, folders, files in os.walk(home):
        folders[:] = [f for f in folders if not f.startswith(".") and f != "node_modules"]
        for name in [*files, *folders]:
            if not name.startswith(".") and all(word in name.lower() for word in wanted):
                found.append(c.show(Path(folder, name)))
                if len(found) == 60:
                    return "\n".join(found) + "\n…there may be more"
    return "\n".join(found) or "Nothing matched. Only names are searched, not what is inside files."


def read_file(c: Context, path: str) -> str:
    file = c.place(path)
    if not file.is_file():
        raise ToolError(f"There is no file at {c.show(file)}.")
    with file.open("rb") as handle:
        data = handle.read(40_000)
    if b"\0" in data:
        raise ToolError("That is not a text file, so it can only be opened in an app.")
    c.read_files = True
    text = data.decode("utf-8", errors="replace")
    return text + ("\n…the rest was cut off" if file.stat().st_size > len(data) else "")


def web_search(c: Context, query: str) -> str:
    results = web_access.search(query)
    c.read_web = True
    c.learn(r["url"] for r in results)
    return "\n\n".join(f"{r['title'].strip()}\n{r['url']}\n{r['about'].strip()}" for r in results) or "No results."


def web_read(c: Context, url: str) -> str:
    final, kind, text = web_access.fetch(url)
    c.read_web = True
    links: list[str] = []
    if "html" in kind:
        text, links = web_access.readable(final, text)
    c.learn([final, *links])
    listed = "\n".join(links[:30])
    return f"{text[:16_000]}\n\nLinks:\n{listed}" if listed else text[:16_000]


# Things you can easily undo

def open_app(c: Context, name: str) -> str:
    wanted = name.strip().lower()
    everything = apps.installed().values()
    match = next((a for a in everything if a["name"].lower() == wanted), None) or \
        next((a for a in everything if wanted and wanted in a["name"].lower()), None)
    if not match:
        raise ToolError(f"No app called {name} is installed.")
    apps.launch(match["id"])
    return f"{match['name']} was opened."


def open_item(c: Context, target: str) -> str:
    if is_url(target):
        if urlparse(target).scheme not in ("http", "https"):
            raise ToolError("Only web addresses and files can be opened.")
        apps.start(["xdg-open", target])
        return "It was opened in the browser."
    path = c.place(target)
    if not path.exists():
        raise ToolError(f"There is nothing at {c.show(path)}.")
    apps.start(["xdg-open", str(path)])
    return f"{c.show(path)} was opened."


def write_file(c: Context, path: str, text: str) -> str:
    file = c.place(path)
    if file.is_dir():
        raise ToolError(f"{c.show(file)} is a folder.")
    if file.exists():
        trash(c, path)  # the old version stays recoverable
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("x", encoding="utf-8") as handle:
        handle.write(text)
    return f"Saved {c.show(file)}."


def make_folder(c: Context, path: str) -> str:
    folder = c.place(path)
    folder.mkdir(parents=True, exist_ok=True)
    return f"{c.show(folder)} is there."


def move_item(c: Context, source: str, destination: str) -> str:
    start, end = c.place(source), c.place(destination)
    if not start.exists():
        raise ToolError(f"There is nothing at {c.show(start)}.")
    if end.is_dir():
        end = end / start.name
    if end.exists():
        raise ToolError(f"{c.show(end)} already exists. Nothing was moved.")
    if start == c.home.resolve() or end.is_relative_to(start):
        raise ToolError("That cannot be moved there.")
    end.parent.mkdir(parents=True, exist_ok=True)
    start.rename(end)
    return f"Moved {c.show(start)} to {c.show(end)}."


def add_task(c: Context, text: str) -> str:
    c.profile.add_task(text)
    return "It is on the list."


def finish_task(c: Context, text: str) -> str:
    wanted = text.strip().lower()
    for task in c.profile.data["tasks"]:
        if wanted and wanted in task["text"].lower() and not task["done"]:
            c.profile.set_task(task["id"], True)
            return f"Ticked off: {task['text']}"
    raise ToolError("No open task matches that.")


def remember(c: Context, text: str) -> str:
    c.profile.remember(text)
    return "Remembered."


def change_look(c: Context, colour: str = "", mode: str = "") -> str:
    try:
        c.profile.update({k: v for k, v in (("accent", colour), ("mode", mode)) if v})
    except ValueError as error:
        raise ToolError(str(error)) from error
    return "; ".join(look.apply(c.profile)) or "The new look is on."


def draft_email(c: Context, to: str, subject: str, body: str) -> str:
    if to and not re.fullmatch(r"[^\s@?&,<>]+@[^\s@?&,<>]+", to):
        raise ToolError("Give one plain email address, or leave it empty.")
    apps.start(["xdg-open", f"mailto:{quote(to, safe='@')}?subject={quote(subject)}&body={quote(body)}"])
    return "The draft is open in their email app. It has not been sent; only they can send it."


# Things that always wait for you

def trash(c: Context, path: str) -> str:
    item = c.place(path)
    if not item.exists() or item == c.home.resolve():
        raise ToolError("There is nothing there to remove.")
    result = _run(["gio", "trash", str(item)])
    if result.returncode:
        raise ToolError(result.stderr.strip() or "It could not be moved to the trash.")
    return f"{c.show(item)} is in the trash."


def run_command(c: Context, command: str) -> str:
    try:
        result = _run(["bash", "-c", command], cwd=c.home, timeout=120)
    except subprocess.TimeoutExpired as error:
        raise ToolError("It was stopped after two minutes.") from error
    c.read_files = c.read_web = True  # it could have shown anything
    output = (result.stdout + result.stderr).strip()
    return f"Exit code {result.returncode}\n{output[-12_000:]}"


def change_system(c: Context, action: str, feature: str = "") -> str:
    if action not in SYSTEM_ACTIONS:
        raise ToolError(f"action must be one of: {', '.join(SYSTEM_ACTIONS)}")
    if action not in ("enable", "disable"):
        return c.system([action])
    if feature not in features.FEATURES:
        raise ToolError(f"feature must be one of: {', '.join(features.FEATURES)}")
    return c.system([action, feature])


def switch_vpn(c: Context, name: str, on: str) -> str:
    try:
        (vpn.up if on == "on" else vpn.down)(vpn.clean_name(name))
    except vpn.VpnError as error:
        raise ToolError(str(error)) from error
    return f"{name} is {'on' if on == 'on' else 'off'}."


# How careful to be with each, given its arguments

def _risky_file(c: Context, given: str) -> bool:
    path = c.place(given)
    return path.suffix.lower() in RUNS or (path.is_file() and bool(path.stat().st_mode & 0o111))


def _care_search(c, a):
    # Private files plus a page that may be steering the model is how secrets leak out.
    return ASK if c.read_files and c.read_web else LOOK


def _care_url(c, a):
    return LOOK if c.knows(a["url"]) else ASK


def _care_open(c, a):
    if is_url(a["target"]):
        return ACT if c.knows(a["target"]) else ASK
    return ASK if _risky_file(c, a["target"]) else ACT


def _care_write(c, a):
    return ASK if c.place(a["path"]).exists() or _risky_file(c, a["path"]) else ACT


def _care_move(c, a):
    target = Path(a["destination"])
    return ASK if target.suffix.lower() in RUNS and target.suffix.lower() != Path(a["source"]).suffix.lower() else ACT


def _care_remember(c, a):
    # A page must not be able to plant a lasting belief about you.
    return ASK if c.read_web else ACT


@dataclass(frozen=True)
class Tool:
    run: Callable[..., str]
    about: str
    inputs: dict[str, str]
    says: str  # how a step is shown to you, filled in from the real arguments
    care: str | Callable = LOOK
    optional: tuple[str, ...] = ()
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def schema(self) -> dict:
        kinds = {name: {"type": "string", "description": text,
                        **({"enum": list(self.choices[name])} if name in self.choices else {})}
                 for name, text in self.inputs.items()}
        return {"type": "object", "properties": kinds, "additionalProperties": False,
                "required": [name for name in self.inputs if name not in self.optional]}

    def check(self, arguments) -> dict[str, str]:
        """Small models get arguments wrong; say how instead of guessing."""
        if not isinstance(arguments, dict):
            raise ToolError("The arguments must be an object.")
        unknown = set(arguments) - set(self.inputs)
        missing = [n for n in self.inputs if n not in self.optional and n not in arguments]
        if unknown or missing:
            raise ToolError(f"Expected {', '.join(self.inputs) or 'no arguments'}"
                            + (f"; missing {', '.join(missing)}" if missing else ""))
        for name, value in arguments.items():
            if not isinstance(value, str):
                raise ToolError(f"{name} must be text")
            if name in self.choices and value not in self.choices[name] and not (value == "" and name in self.optional):
                raise ToolError(f"{name} must be one of: {', '.join(self.choices[name])}")
        return arguments

    def careful(self, context: Context, arguments: dict) -> str:
        return self.care(context, arguments) if callable(self.care) else self.care

    def label(self, arguments: dict) -> str:
        filled = {name: visible(arguments.get(name, "")) for name in self.inputs}
        return self.says.format(**filled).strip()


PATH = "Path in the home folder, such as ~/Documents/list.txt"
TOOLS: dict[str, Tool] = {
    "computer_status": Tool(computer_status, "Check this computer: battery, memory, disk, problems, features, VPNs.",
                            {}, "Check the computer"),
    "list_apps": Tool(list_apps, "List installed apps.", {}, "List your apps"),
    "list_files": Tool(list_files, "List what is in a folder.", {"folder": PATH}, "Look in {folder}"),
    "find_files": Tool(find_files, "Find files and folders by name.", {"words": "Words in the name"},
                       "Find files named “{words}”"),
    "read_file": Tool(read_file, "Read a text file.", {"path": PATH}, "Read {path}"),
    "web_search": Tool(web_search, "Search the web. Never put private details in a search.",
                       {"query": "What to search for"}, "Search the web for “{query}”", _care_search),
    "web_read": Tool(web_read, "Read a web page found in a search, on another page, or given by the person.",
                     {"url": "Full address"}, "Read {url}", _care_url),
    "open_app": Tool(open_app, "Open an installed app.", {"name": "The app's name"}, "Open {name}", ACT),
    "open_item": Tool(open_item, "Open a file, folder or web address on the person's screen.",
                      {"target": "Path or web address"}, "Open {target}", _care_open),
    "write_file": Tool(write_file, "Save a text file. An existing file is replaced only if the person agrees.",
                       {"path": PATH, "text": "Everything the file should contain"}, "Save {path}\n\n{text}", _care_write),
    "make_folder": Tool(make_folder, "Make a folder.", {"path": PATH}, "Make the folder {path}", ACT),
    "move_item": Tool(move_item, "Move or rename a file or folder. Never replaces anything.",
                      {"source": PATH, "destination": PATH}, "Move {source} to {destination}", _care_move),
    "add_task": Tool(add_task, "Add something to the person's to-do list.", {"text": "The task"},
                     "Add “{text}” to your list", ACT),
    "finish_task": Tool(finish_task, "Tick off a task.", {"text": "Words from the task"}, "Tick off “{text}”", ACT),
    "remember": Tool(remember, "Remember a lasting fact about the person.", {"text": "The fact"},
                     "Remember “{text}”", _care_remember),
    "change_look": Tool(change_look, "Change the desktop colour, or switch between dark and light.",
                        {"colour": "Like #4f8ff7", "mode": "dark or light"}, "Change your look: {colour} {mode}", ACT,
                        optional=("colour", "mode"), choices={"mode": ("dark", "light")}),
    "draft_email": Tool(draft_email, "Open an email draft. It cannot send; the person does that.",
                        {"to": "One address, or empty", "subject": "Subject", "body": "Text"},
                        "Draft an email to {to}: {subject}\n\n{body}", ACT),
    "trash": Tool(trash, "Move a file or folder to the trash.", {"path": PATH}, "Move {path} to the trash", ASK),
    "run_command": Tool(run_command, "Run a shell command as the person. Use only when no other tool fits.",
                        {"command": "Bash command"}, "Run: {command}", ASK),
    "change_system": Tool(change_system, "Update, clean up or roll back the system, or switch a feature on or off.",
                          {"action": "What to do", "feature": "Which feature, for enable and disable"},
                          "Change the system: {action} {feature}", ASK, optional=("feature",),
                          choices={"action": SYSTEM_ACTIONS}),
    "switch_vpn": Tool(switch_vpn, "Connect or disconnect a VPN.", {"name": "The VPN's name", "on": "on or off"},
                       "Turn the VPN {name} {on}", ASK, choices={"on": ("on", "off")}),
}
