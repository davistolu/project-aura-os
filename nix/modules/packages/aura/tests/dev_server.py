"""Run AURA Home against a sample machine, for working on the interface without AURA installed.

    python tests/dev_server.py [port]
"""

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixture import sample_machine  # noqa: E402

folder = Path(tempfile.mkdtemp(prefix="aura-dev-"))
for home in ("HOME", "USERPROFILE"):  # the assistant must not touch your real files
    os.environ[home] = str(folder / "home")
os.environ["XDG_CONFIG_HOME"] = str(folder / "config")
os.environ["XDG_DATA_HOME"] = str(folder / "share")
os.environ["AURA_STATE"] = str(folder / "state")
os.environ["AURA_SETTINGS"] = str(folder / "aura-settings.json")

from aura_os import assistant  # noqa: E402
from aura_os.profile import Profile  # noqa: E402
from aura_os.server import Home  # noqa: E402

apps = folder / "share/applications"
apps.mkdir(parents=True)
for app_id, name in (("files", "Files"), ("browser", "LibreWolf"), ("writer", "LibreOffice Writer"), ("music", "Elisa")):
    (apps / f"{app_id}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={app_id}\n")
(folder / "state/vpn").mkdir(parents=True)
(folder / "state/vpn/sample.json").write_text('{"endpoints": [["192.0.2.1", 51820]]}')



class Rehearsal:
    """Stands in for a model: always looks, writes, then asks to run a command."""

    steps = 10

    def __init__(self, system, history, goal):
        self.turns = [
            [("computer_status", {})],
            [("write_file", {"path": "~/Documents/plan.txt", "text": "1. Rest"}), ("trash", {"path": "~/no-such-file"})],
            [("run_command", {"command": "echo the disk is fine\ndf -h ~"})],
        ]

    def next(self):
        time.sleep(1)
        calls = self.turns.pop(0) if self.turns else []
        return "" if calls else "I checked the computer and saved a plan.", [
            assistant.Call(str(i), *call) for i, call in enumerate(calls)]

    def results(self, results):
        pass


assistant.BRAINS["local"] = Rehearsal
server = Home(Profile(folder / "profile.json"), log=folder / "log.jsonl", port=int(sys.argv[1]) if len(sys.argv) > 1 else 0,
              machine=sample_machine(folder / "root"))
if os.environ.get("AURA_DEV_KEY"):
    server.key = os.environ["AURA_DEV_KEY"]
print(server.url, flush=True)
server.serve_forever()
