"""Boots the real AURA image in a virtual machine, installs it to an empty disk, and boots that disk.

    python3 nix/tests/end_to_end.py aura.iso OUTPUT_FOLDER

Needs qemu-system-x86_64 with KVM, OVMF firmware, sshpass, 7z and an internet connection.
Screenshots and logs end up in the output folder.
"""

import json
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
FIRMWARE = ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd")
PORT = 2222


class Machine:
    def __init__(self, folder: Path, name: str, extra: list[str]):
        self.folder, self.name, self.socket = folder, name, folder / f"{name}.sock"
        self.process = subprocess.Popen([
            "qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "8192", "-display", "none",
            "-machine", "q35", "-device", "virtio-vga", "-device", "virtio-rng-pci",
            "-drive", f"if=pflash,format=raw,readonly=on,file={FIRMWARE[0]}",
            "-drive", f"if=pflash,format=raw,file={folder / 'firmware.fd'}",
            "-drive", f"if=virtio,format=qcow2,file={folder / 'disk.qcow2'}",
            "-nic", f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{PORT}-:22",
            "-qmp", f"unix:{self.socket},server=on,wait=off", "-serial", f"file:{folder / (name + '-serial.log')}", *extra])

    def picture(self, title: str) -> None:
        with socket.socket(socket.AF_UNIX) as link:
            link.connect(str(self.socket))
            stream = link.makefile("rw")
            stream.readline()
            for command in ({"execute": "qmp_capabilities"}, {"execute": "screendump", "arguments": {
                    "filename": str(self.folder / f"{title}.png"), "format": "png"}}):
                stream.write(json.dumps(command) + "\n")
                stream.flush()
                while "return" not in (reply := json.loads(stream.readline())):
                    if "error" in reply:
                        print("No picture:", reply)
                        return

    def run(self, user: str, password: str, command: str, timeout: int = 120, stdin: str | None = None) -> str:
        done = subprocess.run(
            ["sshpass", "-p", password, "ssh", "-p", str(PORT), "-o", "StrictHostKeyChecking=no", "-o", "LogLevel=ERROR",
             "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=5", f"{user}@127.0.0.1", command],
            input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
        if done.returncode:
            raise RuntimeError(f"{command!r} failed ({done.returncode}):\n{done.stdout[-15000:]}")
        return done.stdout

    def wait(self, user: str, password: str, command: str, seconds: int) -> str:
        end = time.monotonic() + seconds
        while True:
            if self.process.poll() is not None:
                raise RuntimeError(f"{self.name}: the virtual machine stopped")
            try:
                return self.run(user, password, command, timeout=30)
            except (RuntimeError, subprocess.TimeoutExpired):
                if time.monotonic() > end:
                    self.picture(f"{self.name}-stuck")
                    raise
                time.sleep(5)

    def off(self, user: str, password: str) -> None:
        try:
            self.run(user, password, "sudo systemctl poweroff", timeout=30)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass  # the connection drops as it shuts down
        self.process.wait(timeout=180)


def step(text: str) -> None:
    print(f"\n=== {text}", flush=True)


def main(iso: Path, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIRMWARE[1], folder / "firmware.fd")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", folder / "disk.qcow2", "40G"], check=True)

    # Start the image's own kernel directly, to give the live user a password for SSH.
    boot = folder / "boot"
    subprocess.run(["7z", "x", "-y", f"-o{boot}", iso, "boot", "EFI/BOOT/grub.cfg"], check=True, stdout=subprocess.DEVNULL)
    menu = (boot / "EFI/BOOT/grub.cfg").read_text()
    kernel, options = re.search(r"^\s*linux (\S+) \S*isoboot\S* (.*)$", menu, re.M).groups()
    initrd = re.search(r"^\s*initrd (\S+)", menu, re.M).group(1)
    live = Machine(folder, "live", [
        "-cdrom", str(iso), "-kernel", str(boot / kernel.lstrip("/")), "-initrd", str(boot / initrd.lstrip("/")),
        "-append", f"{options} live.nixos.passwd=live console=ttyS0"])
    try:
        step("The live desktop starts")
        live.wait("nixos", "live", "pgrep plasmashell", 420)
        live.wait("nixos", "live", "pgrep -f calamares", 120)
        time.sleep(20)
        live.picture("1-live-installer")
        print(live.run("nixos", "live", "grep PRETTY_NAME /etc/os-release; aura status"))

        step("Installing to the empty disk")
        live.wait("nixos", "live", "curl -sfo /dev/null https://cache.nixos.org/nix-cache-info", 60)
        python = live.run("nixos", "live", "ls /nix/store/*-python3-3*/bin/python3 | head -1").strip()
        live.run("nixos", "live", "cat > install.py", stdin=(HERE / "unattended_install.py").read_text())
        log = live.run("nixos", "live", f"sudo {python} install.py 2>&1", timeout=5400)
        (folder / "install.log").write_text(log)
        print(log[-6000:])
        live.off("nixos", "live")
    finally:
        live.process.kill()

    installed = Machine(folder, "installed", [])
    ada = ("ada", "ada")
    try:
        step("The installed system starts by itself")
        installed.wait(*ada, "pgrep plasmashell", 420)
        installed.wait(*ada, "pgrep -f aura-home", 120)
        time.sleep(20)
        installed.picture("2-installed-welcome")

        step("It is healthy")
        print(installed.run(*ada, "aura status; aura doctor || true; hostname; df -h / /boot/efi"))
        failed = installed.run(*ada, "systemctl --failed --plain --no-legend").strip()
        if failed:
            raise RuntimeError(f"Services failed:\n{failed}")
        installed.run(*ada, "command -v librewolf libreoffice wine dolphin systemsettings konsole")

        step("Setting it up as a person would")
        installed.run(*ada, "aura look --accent '#4f8ff7' >/dev/null || true; aura remember I like tea")

        step("Switching a feature on rebuilds the system, and going back works")
        installed.run(*ada, "sudo aura enable phone 2>&1", timeout=1800)
        installed.run(*ada, "command -v kdeconnect-cli")
        before = installed.run(*ada, "aura generations")
        print(before)
        if len(before.strip().splitlines()) != 2:
            raise RuntimeError("there should be two versions to choose from")
        installed.run(*ada, "sudo aura rollback 2>&1", timeout=600)
        installed.run(*ada, "! command -v kdeconnect-cli")
        installed.off(*ada)
    finally:
        installed.process.kill()
    step("Everything worked")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
