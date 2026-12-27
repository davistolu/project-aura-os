"""Optional parts of the system, switched on and off without editing Nix.

The choices live in /etc/nixos/aura-settings.json, which modules/default.nix reads
on the next rebuild.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

SETTINGS = Path(os.environ.get("AURA_SETTINGS", "/etc/nixos/aura-settings.json"))

# Keep these keys and defaults in step with modules/features.nix (tests check it).
FEATURES = {
    "office": ("Office", "LibreOffice for documents, spreadsheets and slides.", True),
    "windows-apps": ("Windows apps", "Open many .exe programs through Wine.", True),
    "gaming": ("Gaming", "Steam, GameMode and MangoHud. Includes proprietary software.", False),
    "developer": ("Developer", "Git, containers, editors and per-project environments.", False),
    "creative": ("Creative", "Krita, Inkscape, Kdenlive and Audacity.", False),
    "assistant": ("Assistant", "A private AI model that runs on this PC and can act for you. About a 2 GB download.", False),
    "phone": ("Phone link", "Share files, notifications and the clipboard with your phone (KDE Connect).", False),
    "virtual-machines": ("Virtual machines", "Run other systems, including Windows, in a window.", False),
    "tor": ("Tor Browser", "Browse through the Tor network for the strongest anonymity.", False),
    "nvidia": ("NVIDIA graphics", "The proprietary NVIDIA driver, for RTX and GTX 16 cards or newer.", False),
    "auto-update": ("Automatic updates", "Prepare updates daily; they apply at the next restart.", False),
}


def load(path: Path | None = None) -> dict[str, bool]:
    state = {name: default for name, (_, _, default) in FEATURES.items()}
    try:
        saved = json.loads((path or SETTINGS).read_text(encoding="utf-8")).get("features", {})
    except FileNotFoundError:
        return state
    state.update({k: v for k, v in saved.items() if k in FEATURES and isinstance(v, bool)})
    return state


def save(name: str, enabled: bool, path: Path | None = None) -> str | None:
    """Record a choice and return the previous file text, so a failed rebuild can undo it."""
    if name not in FEATURES:
        raise KeyError(name)
    path = path or SETTINGS
    previous = path.read_text(encoding="utf-8") if path.exists() else None
    data = json.loads(previous) if previous else {}
    data.setdefault("features", {})[name] = enabled
    write(path, json.dumps(data, indent=2) + "\n")
    return previous


def restore(previous: str | None, path: Path | None = None) -> None:
    path = path or SETTINGS
    if previous is None:
        path.unlink(missing_ok=True)
    else:
        write(path, previous)


def write(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
