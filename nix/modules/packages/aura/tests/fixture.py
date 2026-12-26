"""A small fake Linux file tree with known readings."""

from pathlib import Path

from aura_os.system import Machine

FILES = {
    "etc/os-release": 'NAME="AURA"\nPRETTY_NAME="AURA 26.11 (sample)"\n',
    "proc/sys/kernel/osrelease": "6.18.1\n",
    "proc/uptime": "7260.50 100.0\n",
    "proc/stat": "cpu  100 0 100 700 100 0 0 0 0 0\n",
    "proc/cpuinfo": "processor\t: 0\nmodel name\t: Sample CPU\n\nprocessor\t: 1\nmodel name\t: Sample CPU\n",
    "proc/meminfo": "MemTotal: 8192000 kB\nMemFree: 1000 kB\nMemAvailable: 4096000 kB\nSwapTotal: 2048 kB\nSwapFree: 1024 kB\n",
    "sys/class/hwmon/hwmon0/name": "acpitz\n",
    "sys/class/hwmon/hwmon0/temp1_input": "99000\n",
    "sys/class/hwmon/hwmon1/name": "coretemp\n",
    "sys/class/hwmon/hwmon1/temp1_input": "47500\n",
    "sys/class/power_supply/AC/online": "1\n",
    "sys/class/power_supply/BAT0/capacity": "81\n",
    "sys/class/power_supply/BAT0/status": "Discharging\n",
    "sys/class/power_supply/BAT0/energy_full": "30000000\n",
    "sys/class/power_supply/BAT0/energy_full_design": "54000000\n",
}


def sample_machine(root: Path) -> Machine:
    for name, text in FILES.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    return Machine(root)
