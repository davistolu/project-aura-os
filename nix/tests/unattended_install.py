"""Runs inside the live system, as root: installs AURA to /dev/vda without the installer's window.

It partitions the disk, then calls the very same install module the window uses. The only
addition is a way in for the test (SSH and a known password), which real installs don't get.
"""

import importlib.util
import os
import subprocess
import sys
import types
from pathlib import Path

ROOT = "/tmp/calamares-root"
TEST_ACCESS = """{ ... }:
{
  services.openssh.enable = true;
  services.openssh.settings.PasswordAuthentication = true;
  users.users.ada.password = "ada";
  security.sudo.wheelNeedsPassword = false;
}
"""


def sh(command: str) -> None:
    print("+", command, flush=True)
    subprocess.run(command, shell=True, check=True)


sh("parted -s /dev/vda mklabel gpt mkpart EFI fat32 1MiB 301MiB set 1 esp on mkpart aura ext4 301MiB 100%")
sh("udevadm settle; mkfs.fat -F32 -n EFI /dev/vda1; mkfs.ext4 -qF -L aura /dev/vda2")
sh(f"mkdir -p {ROOT}; mount /dev/vda2 {ROOT}; mkdir -p {ROOT}/boot/efi; mount /dev/vda1 {ROOT}/boot/efi")

values = {
    "rootMountPoint": ROOT, "firmwareType": "efi", "bootLoader": None, "hostname": "aura-test",
    "partitions": [
        {"mountPoint": "/", "fs": "ext4", "fsName": "ext4", "claimed": True, "device": "/dev/vda2", "uuid": ""},
        {"mountPoint": "/boot/efi", "fs": "fat32", "fsName": "fat32", "claimed": True, "device": "/dev/vda1", "uuid": ""},
    ],
    "locationRegion": "Africa", "locationZone": "Lagos",
    "localeConf": {"LANG": "en_GB.UTF-8/UTF-8", **{f"LC_{n}": "en_GB.UTF-8/UTF-8" for n in (
        "ADDRESS", "IDENTIFICATION", "MEASUREMENT", "MONETARY", "NAME", "NUMERIC", "PAPER", "TELEPHONE", "TIME")}},
    "keyboardLayout": "us", "keyboardVariant": "", "keyboardVConsoleKeymap": "us",
    "username": "ada", "fullname": "Ada Lovelace", "autoLoginUser": "ada",
}


def host(command, _callback=None, stdin=None):
    if command[:2] == ["cp", "/dev/stdin"] and command[2].endswith("/configuration.nix"):
        stdin = stdin.replace("      ./aura\n", "      ./aura\n      ./test-access.nix\n")
        Path(ROOT, "etc/nixos/test-access.nix").write_text(TEST_ACCESS)
    subprocess.run(command, input=stdin, text=True, check=True)


sys.modules["libcalamares"] = types.SimpleNamespace(
    utils=types.SimpleNamespace(
        gettext_path=lambda: None, gettext_languages=lambda: [], host_env_process_output=host,
        debug=lambda text: print(text, flush=True), warning=lambda text: print("WARNING", text, flush=True),
        error=lambda text: print("ERROR", text, flush=True)),
    job=types.SimpleNamespace(setprogress=lambda value: None),
    globalstorage=types.SimpleNamespace(value=values.get),
)

# The module path is baked into the installer that is on this image.
desktop_file = Path("/run/current-system/sw/share/calamares/branding/aura").resolve()
module = desktop_file.parents[3] / "lib/calamares/modules/nixos/main.py"
spec = importlib.util.spec_from_file_location("installer", module)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
problem = installer.run()
if problem:
    print("\n".join(str(p) for p in problem)[-20000:])
    sys.exit(1)
sh(f"cat {ROOT}/etc/nixos/configuration.nix; df -h {ROOT}; sync; umount -R {ROOT}")
