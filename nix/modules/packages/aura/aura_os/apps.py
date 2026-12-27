"""Installed applications and recently used files, for your home screen."""

from __future__ import annotations

import configparser
import os
import subprocess
import urllib.parse
import xml.etree.ElementTree as ElementTree
from pathlib import Path


def data_dirs() -> list[Path]:
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    system = os.environ.get("XDG_DATA_DIRS") or "/run/current-system/sw/share"
    return [Path(p) for p in [home, *system.split(":")] if p]


def installed() -> dict[str, dict]:
    """Launchable apps by id, first directory wins, as the desktop spec says."""
    found: dict[str, dict] = {}
    for base in data_dirs():
        folder = base / "applications"
        for file in sorted(folder.rglob("*.desktop")):
            app_id = "-".join(file.relative_to(folder).parts)
            if app_id in found:
                continue
            entry = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                entry.read(file, encoding="utf-8")
                info = entry["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            hidden = info.get("NoDisplay", "false") == "true" or info.get("Hidden", "false") == "true"
            if info.get("Type") != "Application":
                continue
            found[app_id] = {"id": app_id, "name": info.get("Name", app_id), "path": str(file), "hidden": hidden}
    return {k: v for k, v in found.items() if not v["hidden"]}


def recent(limit: int = 6, path: Path | None = None) -> list[dict]:
    path = path or data_dirs()[0] / "recently-used.xbel"
    try:
        bookmarks = ElementTree.parse(path).getroot().findall("bookmark")
    except (OSError, ElementTree.ParseError):
        return []
    files = []
    for mark in sorted(bookmarks, key=lambda b: b.get("modified", ""), reverse=True):
        link = urllib.parse.urlparse(mark.get("href", ""))
        if link.scheme != "file":
            continue
        target = Path(urllib.parse.unquote(link.path))
        if target.is_file():
            files.append({"name": target.name, "folder": target.parent.name, "path": str(target)})
        if len(files) == limit:
            break
    return files


def start(command: list[str]) -> None:
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def launch(app_id: str) -> bool:
    app = installed().get(app_id)
    if app:
        start(["gio", "launch", app["path"]])
    return app is not None


def open_file(path: str) -> bool:
    known = any(file["path"] == path for file in recent(50))
    if known:
        start(["xdg-open", path])
    return known
