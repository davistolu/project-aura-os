"""Real readings of the running machine.

Everything here comes from the kernel or the Nix profile. A value that cannot be
read is reported as None; nothing is ever estimated or filled in.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _int(path: Path) -> int | None:
    text = _read(path)
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


class Machine:
    """The machine rooted at `root` (tests point this at a fixture tree)."""

    def __init__(self, root: str | Path = "/"):
        self.root = Path(root)

    def path(self, rel: str) -> Path:
        return self.root / rel.lstrip("/")

    def os_name(self) -> str | None:
        text = _read(self.path("/etc/os-release")) or ""
        match = re.search(r'^PRETTY_NAME="?([^"\n]*)"?', text, re.M)
        return match.group(1) if match else None

    def kernel(self) -> str | None:
        return _read(self.path("/proc/sys/kernel/osrelease"))

    def uptime_seconds(self) -> int | None:
        text = _read(self.path("/proc/uptime"))
        return int(float(text.split()[0])) if text else None

    def _cpu_ticks(self) -> tuple[int, int] | None:
        text = _read(self.path("/proc/stat"))
        if not text or not text.startswith("cpu "):
            return None
        # user nice system idle iowait irq softirq steal (guest time is already in user)
        ticks = [int(n) for n in text.splitlines()[0].split()[1:9]]
        return sum(ticks), ticks[3] + ticks[4]

    def cpu(self, sample: float = 0.2) -> dict:
        info = _read(self.path("/proc/cpuinfo")) or ""
        model = re.search(r"^model name\s*:\s*(.+)$", info, re.M)
        threads = len(re.findall(r"^processor\s*:", info, re.M)) or None
        before = self._cpu_ticks()
        time.sleep(sample)
        after = self._cpu_ticks()
        usage = None
        if before and after and after[0] > before[0]:
            busy = 1 - (after[1] - before[1]) / (after[0] - before[0])
            usage = round(max(0.0, min(1.0, busy)) * 100, 1)
        return {
            "model": model.group(1).strip() if model else None,
            "threads": threads,
            "usage_percent": usage,
            "temperature_c": self._cpu_temperature(),
        }

    def _cpu_temperature(self) -> float | None:
        for hwmon in sorted(self.path("/sys/class/hwmon").glob("hwmon*")):
            if _read(hwmon / "name") in ("coretemp", "k10temp", "zenpower"):
                value = _int(hwmon / "temp1_input")
                if value is not None:
                    return round(value / 1000, 1)
        return None

    def memory(self) -> dict | None:
        text = _read(self.path("/proc/meminfo"))
        if not text:
            return None
        kib = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+) kB", text, re.M)}
        if "MemTotal" not in kib or "MemAvailable" not in kib:
            return None
        return {
            "total_mb": kib["MemTotal"] // 1024,
            "used_mb": (kib["MemTotal"] - kib["MemAvailable"]) // 1024,
            "swap_total_mb": kib.get("SwapTotal", 0) // 1024,
            "swap_used_mb": (kib.get("SwapTotal", 0) - kib.get("SwapFree", 0)) // 1024,
        }

    def disk(self) -> dict | None:
        try:
            usage = shutil.disk_usage(self.root)
        except OSError:
            return None
        return {
            "total_gb": round(usage.total / 1e9, 1),
            "free_gb": round(usage.free / 1e9, 1),
            "used_percent": round((usage.total - usage.free) / usage.total * 100, 1),
        }

    def battery(self) -> dict | None:
        for supply in sorted(self.path("/sys/class/power_supply").glob("BAT*")):
            percent = _int(supply / "capacity")
            if percent is None:
                continue
            health = None
            for unit in ("energy", "charge"):
                full = _int(supply / f"{unit}_full")
                design = _int(supply / f"{unit}_full_design")
                if full and design:
                    health = min(100, round(full / design * 100))
                    break
            return {"percent": percent, "status": _read(supply / "status"), "health_percent": health}
        return None

    def generations(self) -> list[dict]:
        profiles = self.path("/nix/var/nix/profiles")
        try:
            current = os.readlink(profiles / "system")
        except OSError:
            current = None
        found = []
        for link in profiles.glob("system-*-link"):
            match = re.fullmatch(r"system-(\d+)-link", link.name)
            if match:
                built = datetime.fromtimestamp(link.lstat().st_mtime)
                found.append({
                    "number": int(match.group(1)),
                    "built": built.isoformat(timespec="minutes"),
                    "current": current is not None and Path(current).name == link.name,
                })
        return sorted(found, key=lambda g: g["number"], reverse=True)

    def reboot_needed(self) -> bool | None:
        booted, current = self.path("/run/booted-system"), self.path("/run/current-system")
        if not booted.exists() or not current.exists():
            return None
        return any(
            os.path.realpath(booted / part) != os.path.realpath(current / part)
            for part in ("kernel", "initrd", "kernel-modules")
        )

    def snapshot(self) -> dict:
        return {
            "os": self.os_name(),
            "kernel": self.kernel(),
            "uptime_seconds": self.uptime_seconds(),
            "cpu": self.cpu(),
            "memory": self.memory(),
            "disk": self.disk(),
            "battery": self.battery(),
            "generations": self.generations(),
            "reboot_needed": self.reboot_needed(),
        }


def _run(cmd: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return done.returncode, done.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)


def doctor(machine: Machine | None = None, run=_run) -> list[dict]:
    """Health checks. Each is ok / warn / unknown, with what to do about it."""
    machine = machine or Machine()
    results = []

    def add(name: str, state: str, detail: str) -> None:
        results.append({"name": name, "state": state, "detail": detail})

    disk = machine.disk()
    if disk is None:
        add("Disk space", "unknown", "Could not read the system disk.")
    elif disk["free_gb"] < 10:
        add("Disk space", "warn", f"{disk['free_gb']} GB free. Run `aura clean` to remove old system versions.")
    else:
        add("Disk space", "ok", f"{disk['free_gb']} GB free.")

    code, out = run(["systemctl", "--failed", "--no-legend", "--plain"])
    if code != 0:
        add("Services", "unknown", "Could not ask systemd.")
    elif out:
        names = ", ".join(line.split()[0] for line in out.splitlines())
        add("Services", "warn", f"Failed: {names}. See `journalctl -b -u NAME`.")
    else:
        add("Services", "ok", "Nothing has failed.")

    code, out = run(["nmcli", "-t", "networking", "connectivity"])
    if code != 0:
        add("Internet", "unknown", "Could not ask NetworkManager.")
    elif out in ("full", "unknown"):
        add("Internet", "ok" if out == "full" else "unknown", f"NetworkManager reports: {out}.")
    else:
        add("Internet", "warn", f"NetworkManager reports: {out}.")

    battery = machine.battery()
    if battery and battery["health_percent"] is not None:
        health = battery["health_percent"]
        if health < 60:
            add("Battery", "warn", f"Holds {health}% of its original charge. Consider replacing it.")
        else:
            add("Battery", "ok", f"Holds {health}% of its original charge.")

    reboot = machine.reboot_needed()
    if reboot:
        add("Restart", "warn", "An update is waiting for a restart.")
    elif reboot is False:
        add("Restart", "ok", "Running the newest installed system.")

    windows = _windows_in_boot_menu(machine)
    if windows is False:
        add("Windows", "warn", "Windows is on this PC but missing from the boot menu. Run `aura repair-boot`.")
    elif windows:
        add("Windows", "ok", "Available in the boot menu.")
    return results


def _windows_in_boot_menu(machine: Machine) -> bool | None:
    """None when there is no Windows here, or when we are not allowed to look."""
    try:
        if not machine.path("/boot/efi/EFI/Microsoft/Boot/bootmgfw.efi").exists():
            return None
        config = machine.path("/boot/grub/grub.cfg").read_text(errors="replace")
    except OSError:
        return None
    return "bootmgfw.efi" in config
