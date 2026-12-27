import http.client
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aura_os import apps, cli, features, look, vpn  # noqa: E402
from aura_os.profile import Profile  # noqa: E402
from aura_os.server import Home, Job  # noqa: E402
from aura_os.system import Machine, doctor  # noqa: E402
from fixture import sample_machine  # noqa: E402

WG = """[Interface]
PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
Address = 10.0.0.2/32
DNS = 10.0.0.1

[Peer]
PublicKey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = vpn.example.com:51820
"""


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class SystemTest(Folder):
    def test_reads_what_the_kernel_says(self):
        s = sample_machine(self.folder).snapshot()
        self.assertEqual(s["os"], "AURA 26.11 (sample)")
        self.assertEqual(s["uptime_seconds"], 7260)
        self.assertEqual((s["cpu"]["model"], s["cpu"]["threads"]), ("Sample CPU", 2))
        self.assertEqual(s["cpu"]["temperature_c"], 47.5)  # the CPU sensor, not the first one listed
        self.assertEqual((s["memory"]["total_mb"], s["memory"]["used_mb"]), (8000, 4000))
        self.assertEqual(s["battery"], {"percent": 81, "status": "Discharging", "health_percent": 56})

    def test_unknown_stays_unknown(self):
        s = Machine(self.folder).snapshot()
        for value in (s["os"], s["kernel"], s["memory"], s["battery"], s["reboot_needed"],
                      s["cpu"]["model"], s["cpu"]["usage_percent"], s["cpu"]["temperature_c"]):
            self.assertIsNone(value)
        self.assertEqual(s["generations"], [])

    def test_cpu_load_from_two_samples(self):
        machine = Machine(self.folder)
        with mock.patch.object(machine, "_cpu_ticks", side_effect=[(1000, 800), (1100, 875)]):
            self.assertEqual(machine.cpu(sample=0)["usage_percent"], 25.0)

    def test_doctor_reports_problems(self):
        answers = {"systemctl": (0, "cups.service loaded failed failed CUPS"), "nmcli": (0, "none")}
        found = {r["name"]: r for r in doctor(sample_machine(self.folder), run=lambda c: answers[c[0]])}
        self.assertIn("cups.service", found["Services"]["detail"])
        self.assertEqual([found[n]["state"] for n in ("Services", "Internet", "Battery")], ["warn"] * 3)

    def test_doctor_notices_missing_windows_entry(self):
        machine = sample_machine(self.folder)
        for name, text in (("boot/efi/EFI/Microsoft/Boot/bootmgfw.efi", ""), ("boot/grub/grub.cfg", "menuentry AURA")):
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_text(text)
        state = lambda: {r["name"]: r["state"] for r in doctor(machine, run=lambda c: (0, ""))}["Windows"]
        self.assertEqual(state(), "warn")
        (self.folder / "boot/grub/grub.cfg").write_text("chainloader /EFI/Microsoft/Boot/bootmgfw.efi")
        self.assertEqual(state(), "ok")


class ProfileTest(Folder):
    def setUp(self):
        super().setUp()
        self.profile = Profile(self.folder / "aura/profile.json")

    def test_saves_and_reloads(self):
        self.profile.update({"name": "  Ada Lovelace ", "interests": ["maths", "", "maths", "music"]})
        self.profile.remember("I drink tea")
        again = Profile(self.profile.path)
        self.assertEqual((again.first_name(), again.data["interests"]), ("Ada", ["maths", "music"]))
        self.assertIn("I drink tea", again.describe())

    @unittest.skipIf(os.name == "nt", "Windows has no Unix permissions")
    def test_only_you_can_read_it(self):
        self.profile.save()
        self.assertEqual(stat.S_IMODE(self.profile.path.stat().st_mode), 0o600)

    def test_rejects_bad_values_without_changing_anything(self):
        for bad in ({"accent": "red"}, {"mode": "blue"}, {"day_starts": "25:00"}, {"pins": "x"}, {"admin": True}):
            with self.assertRaises(ValueError):
                self.profile.update({"about": "changed", **bad})
        self.assertEqual(self.profile.data["about"], "")

    def test_damaged_file_is_kept(self):
        self.profile.save()
        self.profile.path.write_text("{oops")
        Profile(self.profile.path)
        self.assertEqual(self.profile.path.with_suffix(".damaged.json").read_text(), "{oops")

    def test_greeting_and_day(self):
        self.profile.update({"name": "Ada"})
        at = lambda hour: datetime(2026, 1, 5, hour)
        self.assertEqual([self.profile.greeting(at(h)) for h in (6, 13, 20, 2)],
                         ["Good morning, Ada", "Good afternoon, Ada", "Good evening, Ada", "Good evening, Ada"])
        task = self.profile.add_task("write")
        self.assertEqual(self.profile.day_line(at(10)), "1 thing on your list. Your day wraps up at 17:00.")
        self.profile.set_task(task["id"], True)
        self.assertEqual(self.profile.day_line(at(18)), "Nothing on your list. Your day is done.")


class FeatureTest(Folder):
    def test_save_and_undo(self):
        path = self.folder / "aura-settings.json"
        self.assertFalse(features.load(path)["gaming"])
        self.assertIsNone(features.save("gaming", True, path))
        previous = features.save("office", False, path)
        self.assertEqual((features.load(path)["gaming"], features.load(path)["office"]), (True, False))
        features.restore(previous, path)
        self.assertTrue(features.load(path)["office"])
        features.restore(None, path)
        self.assertFalse(path.exists())

    def test_matches_the_nix_module(self):
        module = Path(__file__).resolve().parents[3] / "features.nix"
        if not module.exists():
            self.skipTest("only the package is present")
        listed = re.findall(r'^\s*(?:"([\w-]+)"|([\w-]+)) = feature (true|false)', module.read_text(encoding="utf-8"), re.M)
        self.assertEqual({(a or b): d == "true" for a, b, d in listed}, {k: v[2] for k, v in features.FEATURES.items()})


class VpnTest(Folder):
    def test_pins_the_server_address(self):
        text, endpoints = vpn.prepare(WG, lookup=lambda host: {"vpn.example.com": "192.0.2.7"}[host])
        self.assertEqual(endpoints, [["192.0.2.7", 51820]])
        self.assertIn("Endpoint = 192.0.2.7:51820", text)
        text, endpoints = vpn.prepare(WG.replace("vpn.example.com", "[2001:db8::1]"), lookup=vpn.resolve)
        self.assertEqual(endpoints, [["2001:db8::1", 51820]])
        self.assertIn("Endpoint = [2001:db8::1]:51820", text)

    def test_rejects_other_files(self):
        for bad in ("hello", WG.replace("Endpoint", "#Endpoint"), WG.replace(":51820", ":99999")):
            with self.assertRaises(vpn.VpnError):
                vpn.prepare(bad, lookup=lambda host: "192.0.2.7")

    def test_names_are_safe_interface_names(self):
        self.assertEqual(vpn.clean_name("Proton VPN (NL) #42 free"), "proton-vpn-nl-4")
        self.assertEqual(vpn.clean_name('x"; drop'), "x-drop")
        with self.assertRaises(vpn.VpnError):
            vpn.clean_name("///")

    def test_rules_block_by_default(self):
        text = vpn.rules("home", [["192.0.2.7", 51820], ["2001:db8::1", 443]])
        self.assertEqual(text.count("policy drop;"), 2)
        self.assertIn("ip daddr 192.0.2.7 udp dport 51820 accept", text)
        self.assertIn("ip6 daddr 2001:db8::1 udp dport 443 accept", text)
        self.assertEqual(text.count("{"), text.count("}"))

    def test_kill_switch_stays_on_if_the_vpn_cannot_connect(self):
        (self.folder / "vpn").mkdir()
        (self.folder / "vpn/home.json").write_text('{"endpoints": [["192.0.2.7", 51820]]}')

        def run(*command, stdin=None):
            if command[:3] == ("nmcli", "connection", "up"):
                raise vpn.VpnError("no route")
            return ""
        with mock.patch.object(vpn, "STATE", self.folder), mock.patch.object(vpn, "_run", run):
            with self.assertRaises(vpn.VpnError):
                vpn.kill_switch_on("home")
            self.assertEqual(vpn.kill_switch(), "home")
            vpn.kill_switch_off()
            self.assertIsNone(vpn.kill_switch())
            self.assertFalse((self.folder / "killswitch.nft").exists())


class HomeTest(Folder):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.folder / "share"), "XDG_DATA_DIRS": str(self.folder / "none")}).start()
        mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.folder / "config")}).start()
        self.home = Home(Profile(self.folder / "p.json"), machine=sample_machine(self.folder / "root"),
                         log=self.folder / "log.jsonl")
        threading.Thread(target=self.home.serve_forever, daemon=True).start()
        self.addCleanup(self.home.server_close)
        self.addCleanup(self.home.shutdown)

    def call(self, method, path, body=None, **headers):
        port = self.home.server_port
        headers = {"Cookie": f"aura{port}={self.home.key}", "Content-Type": "application/json", **headers}
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data) if response.getheader("Content-Type") == "application/json" else data

    def test_strangers_are_turned_away(self):
        for headers in ({"Cookie": ""}, {"Cookie": f"aura{self.home.server_port}=wrong"}, {"Host": "evil.example"}):
            self.assertEqual(self.call("GET", "/api/me", **headers)[0], 403)
            self.assertEqual(self.call("POST", "/api/profile", {"name": "x"}, **headers)[0], 403)
        self.assertEqual(self.call("GET", "/?key=wrong")[0], 403)
        self.assertEqual(self.call("POST", "/api/profile", {"name": "x"}, **{"Content-Type": "text/plain"})[0], 403)

    def test_pages_and_paths(self):
        self.assertEqual(self.call("GET", "/")[0], 200)
        for path in ("/../server.py", "/..%2fserver.py", "/api/nothing"):
            self.assertEqual(self.call("GET", path)[0], 404)

    def test_large_answers_arrive_whole(self):
        for accent in ("#445500", "#445510", "#445520"):
            self.home.profile.update({"accent": accent})
            status, picture = self.call("GET", "/wallpaper")
            self.assertEqual((status, picture[:2], picture[-2:]), (200, b"\xff\xd8", b"\xff\xd9"))

    def test_tasks_and_profile(self):
        self.assertEqual(self.call("POST", "/api/profile", {"name": "Ada"})[1]["first_name"], "Ada")
        self.assertEqual(self.call("POST", "/api/profile", {"accent": "red"})[0], 400)
        task = self.call("POST", "/api/task-add", {"text": "write"})[1]["tasks"][0]
        self.assertTrue(self.call("POST", "/api/task-set", {"id": task["id"], "done": True})[1]["tasks"][0]["done"])

    def test_only_listed_things_can_run(self):
        with mock.patch.object(apps, "start") as start, mock.patch.object(self.home.job, "start", return_value=True) as job:
            self.assertFalse(self.call("POST", "/api/launch", {"id": "/bin/sh"})[1]["ok"])
            self.assertFalse(self.call("POST", "/api/open", {"path": "/etc/passwd"})[1]["ok"])
            self.assertEqual(self.call("POST", "/api/system", {"name": "rm"})[0], 400)
            self.assertEqual(self.call("POST", "/api/feature", {"id": "--help", "on": True})[0], 400)
            start.assert_not_called()
            job.assert_not_called()
            self.call("POST", "/api/feature", {"id": "gaming", "on": True})
            job.assert_called_once_with("feature:gaming", ["enable", "gaming"])

    def test_vpn_key_file_is_removed_after_import(self):
        kept = []

        def start(name, arguments, cleanup=None):
            kept.append(Path(arguments[2]))
            self.assertIn("PrivateKey", kept[0].read_text())
            cleanup()
            return True
        with mock.patch.object(self.home.job, "start", start):
            self.assertTrue(self.call("POST", "/api/vpn-import", {"name": "Home", "text": WG})[1]["started"])
        self.assertFalse(kept[0].exists())
        self.assertEqual(self.call("POST", "/api/vpn-import", {"name": "Home", "text": "nope"})[0], 503)


class OtherTest(Folder):
    def test_job_reports_output_and_failure(self):
        cleaned = []
        with mock.patch("aura_os.server.SELF", "-c"):
            job = Job(elevate=(sys.executable,))
            self.assertTrue(job.start("x", ["print('hello'); raise SystemExit(3)"], lambda: cleaned.append(1)))
            for _ in range(200):
                if not job.running:
                    break
                time.sleep(0.05)
        self.assertEqual((job.code, job.lines, cleaned), (3, ["hello"], [1]))

    def test_recent_files(self):
        file = self.folder / "my notes.txt"
        file.write_text("x")
        listing = self.folder / "recent.xbel"
        listing.write_text('<xbel><bookmark href="file:///gone.txt" modified="2026-02-01"/>'
                           '<bookmark href="https://example.com" modified="2026-03-01"/></xbel>')
        self.assertEqual(apps.recent(path=listing), [])
        self.assertEqual(apps.recent(path=self.folder / "missing"), [])

    def test_wallpaper(self):
        from PIL import Image
        profile = Profile(self.folder / "p.json")
        with mock.patch.object(look.wallpaper, "__defaults__", ("#2fbf9b", "dark", (320, 180))):
            first = look.personal_wallpaper(profile)
            profile.update({"mode": "light"})
            second = look.personal_wallpaper(profile)
        self.assertTrue(first.exists())  # the desktop may still be showing it
        with Image.open(first) as dark, Image.open(second) as light:
            self.assertEqual(dark.size, (320, 180))
            brightness = [i.convert("L").resize((1, 1)).getpixel((0, 0)) for i in (dark, light)]
        self.assertTrue(brightness[0] < 90 < 150 < brightness[1], brightness)

    def test_windows_programs_are_kept_apart(self):
        self.assertEqual(cli.prefix_for(Path("/x/Setup (1).exe")).name, "setup-1")
        self.assertEqual(cli.prefix_for(Path("/x/---.exe")).name, "app")


if __name__ == "__main__":
    unittest.main()
