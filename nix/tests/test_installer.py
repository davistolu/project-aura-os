"""Runs the customised installer with a pretend disk and checks the configuration it writes.

    python nix/tests/test_installer.py UPSTREAM_MAIN_PY

It needs upstream's main.py from nixpkgs (pkgs/by-name/ca/calamares-nixos-extensions).
"""

import importlib.util
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

INSTALLER = Path(__file__).resolve().parents[1] / "installer"
UPSTREAM = Path(sys.argv.pop(1))


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InstallerTest(unittest.TestCase):
    def install(self, windows=False, **changes):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        main = folder / "main.py"
        main.write_text(UPSTREAM.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        load(INSTALLER / "customise.py").installer(main, "/nix/store/aura-modules")

        (folder / "etc/nixos").mkdir(parents=True)
        (folder / "etc/nixos/hardware-configuration.nix").write_text("{ }\n")
        root = {"mountPoint": "/", "fs": "ext4", "fsName": "ext4", "claimed": True, "device": "/dev/vda2",
                "uuid": "u", "luksMapperName": "luks-u", "luksPassphrase": "p"}
        values = {"rootMountPoint": str(folder), "firmwareType": "efi", "bootLoader": None, "partitions": [root],
                  "hostname": None, "locationRegion": "Africa", "locationZone": "Lagos",
                  "localeConf": {"LANG": "en_GB.UTF-8/UTF-8", **{f"LC_{n}": "en_NG/UTF-8" for n in (
                      "ADDRESS", "IDENTIFICATION", "MEASUREMENT", "MONETARY", "NAME", "NUMERIC", "PAPER", "TELEPHONE", "TIME")}},
                  "keyboardLayout": "us", "keyboardVariant": "", "keyboardVConsoleKeymap": "us",
                  "username": "ada", "fullname": "Ada Lovelace", "autoLoginUser": None}
        root.update(changes.pop("root", {}))
        values.update(changes)

        self.commands, self.written = [], {}

        def host(command, _callback=None, stdin=None):
            self.commands.append(command)
            if command[:2] == ["cp", "/dev/stdin"]:
                self.written[Path(command[2]).name] = stdin
        library = types.SimpleNamespace(
            utils=types.SimpleNamespace(
                gettext_path=lambda: None, gettext_languages=lambda: [], host_env_process_output=host,
                debug=lambda text: None, warning=self.fail, error=self.fail),
            job=types.SimpleNamespace(setprogress=lambda value: None),
            globalstorage=types.SimpleNamespace(value=values.get))
        finished = types.SimpleNamespace(stdout=types.SimpleNamespace(readline=lambda: b""), wait=lambda: 0)
        with mock.patch.dict(sys.modules, {"libcalamares": library}), \
                mock.patch.object(subprocess, "check_output", return_value=b""), \
                mock.patch.object(subprocess, "run", return_value=types.SimpleNamespace(returncode=0 if windows else 1)), \
                mock.patch.object(subprocess, "getoutput", return_value="26.11.20261201.abcdef (Zokor)"), \
                mock.patch.object(subprocess, "Popen", return_value=finished) as popen:
            self.assertIsNone(load(main).run())
        self.assertIn("nixos-install", popen.call_args.args[0])
        text = self.written["configuration.nix"]
        self.assertNotIn("@@", text)
        self.assertEqual(text.count("{"), text.count("}"))
        return text

    def test_ordinary_install(self):
        text = self.install()
        for line in ("      ./aura\n", 'networking.hostName = "aura";', "boot.loader.grub.efiSupport = true;",
                     'boot.loader.efi.efiSysMountPoint = "/boot/efi";', 'time.timeZone = "Africa/Lagos";',
                     'users.users."ada"', 'system.stateVersion = "26.11"'):
            self.assertIn(line, text)
        for line in ("systemd-boot", "firefox.enable", "LocalTime", "autoLogin.enable", "plasma6", "keyFile"):
            self.assertNotIn(line, text)
        self.assertTrue(any(c[0] == "cp" and "/nix/store/aura-modules" in c for c in self.commands))

    def test_beside_windows(self):
        self.assertIn("time.hardwareClockInLocalTime = true;", self.install(windows=True))

    def test_signs_in_by_itself_when_asked(self):
        self.assertIn('services.displayManager.autoLogin.user = "ada";', self.install(autoLoginUser="ada"))

    def test_encrypted_disk_has_its_key(self):
        text = self.install(root={"fsName": "luks2"})
        self.assertIn("enableCryptodisk = true;", text)
        self.assertIn('boot.initrd.luks.devices."luks-u".keyFile = "/boot/crypto_keyfile.bin";', text)
        self.assertTrue(any("luksAddKey" in c for c in self.commands))

    def test_btrfs(self):
        self.assertIn('boot.loader.grub.fsIdentifier = "provided";', self.install(root={"fs": "btrfs", "fsName": "btrfs"}))

    def test_stops_when_upstream_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            changed = Path(folder, "main.py")
            changed.write_text(UPSTREAM.read_text(encoding="utf-8").replace("cfg += cfgtail", "cfg += cfgend"), encoding="utf-8")
            with self.assertRaises(SystemExit):
                load(INSTALLER / "customise.py").installer(changed, "/x")


if __name__ == "__main__":
    unittest.main()
