"""Built-in VPN: WireGuard connections in NetworkManager, with a kill switch.

The kill switch is a firewall table that drops everything not going through the VPN.
It is saved and loaded before the network comes up, so it also covers restarts. To
make that possible, server names are resolved to addresses once, at import.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import tempfile
from pathlib import Path

STATE = Path(os.environ.get("AURA_STATE", "/var/lib/aura"))
TABLE = "aura_killswitch"


class VpnError(Exception):
    pass


def clean_name(text: str) -> str:
    # It becomes a network interface name: 15 characters at most, nothing odd.
    name = re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")[:15].strip("-")
    if not name:
        raise VpnError("Give the VPN a name made of letters and numbers.")
    return name


def split_endpoint(endpoint: str) -> tuple[str, int]:
    match = re.fullmatch(r"(?:\[([0-9a-fA-F:]+)\]|([^:\s\[\]]+)):(\d{1,5})", endpoint.strip())
    if not match or not 0 < int(match.group(3)) < 65536:
        raise VpnError(f"The server address is not valid: {endpoint}")
    return match.group(1) or match.group(2), int(match.group(3))


def resolve(host: str) -> str:
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM)
    except OSError as error:
        raise VpnError(f"Could not find the VPN server {host}. Are you online?") from error
    # Prefer IPv4, which works on more networks.
    return sorted(found, key=lambda f: f[0] != socket.AF_INET)[0][4][0]


def prepare(text: str, lookup=resolve) -> tuple[str, list[list]]:
    """Check a WireGuard file and pin its servers. Returns the new text and the endpoints."""
    sections = re.findall(r"^\s*\[(\w+)\]", text, re.M)
    if "Interface" not in sections or "Peer" not in sections or "PrivateKey" not in text:
        raise VpnError("This is not a WireGuard configuration file.")
    endpoints = []

    def pin(match: re.Match) -> str:
        host, port = split_endpoint(match.group(2))
        address = lookup(host)
        endpoints.append([address, port])
        shown = f"[{address}]" if ":" in address else address
        return f"{match.group(1)}{shown}:{port}"

    text = re.sub(r"^(\s*Endpoint\s*=\s*)([^\s#]+)", pin, text, flags=re.M | re.I)
    if not endpoints:
        raise VpnError("The file does not name a VPN server.")
    return text, endpoints


def rules(interface: str, endpoints: list[list]) -> str:
    """nftables rules that only let traffic leave through the VPN."""
    servers = "\n".join(
        f"    {'ip6' if ':' in address else 'ip'} daddr {ipaddress.ip_address(address)} udp dport {int(port)} accept"
        for address, port in endpoints)
    interface = clean_name(interface)
    return f"""table inet {TABLE}
delete table inet {TABLE}
table inet {TABLE} {{
  chain output {{
    type filter hook output priority 0; policy drop;
    oifname "lo" accept
    oifname "{interface}" accept
{servers}
    udp sport 68 udp dport 67 accept
    udp sport 546 udp dport 547 accept
    icmpv6 type {{ nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert }} accept
  }}
  chain forward {{
    type filter hook forward priority 0; policy drop;
    oifname "{interface}" accept
    iifname "{interface}" ct state established,related accept
  }}
}}
"""


def _run(*command: str, stdin: str | None = None) -> str:
    try:
        done = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise VpnError(str(error)) from error
    if done.returncode:
        raise VpnError((done.stderr or done.stdout).strip() or f"{command[0]} failed")
    return done.stdout


def _known() -> dict[str, dict]:
    return {file.stem: json.loads(file.read_text()) for file in sorted((STATE / "vpn").glob("*.json"))}


def _get(name: str) -> dict:
    try:
        return _known()[name]
    except KeyError:
        raise VpnError(f"There is no VPN called {name}.") from None


def kill_switch() -> str | None:
    """The VPN the kill switch is locked to, if it is on."""
    try:
        return (STATE / "killswitch.name").read_text().strip() or None
    except OSError:
        return None


def status() -> dict:
    try:
        active = _run("nmcli", "-t", "-f", "NAME", "connection", "show", "--active").splitlines()
    except VpnError:
        active = []
    return {"kill_switch": kill_switch(),
            "connections": [{"name": name, "connected": name in active} for name in _known()]}


# Below this line everything changes the system. import/remove/kill-switch need root.

def add(file: Path, name: str | None = None) -> str:
    name = clean_name(name or file.stem)
    if name in _known():
        raise VpnError(f"There is already a VPN called {name}.")
    text, endpoints = prepare(file.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as folder:  # private to root; holds the VPN key briefly
        config = Path(folder) / f"{name}.conf"
        config.write_text(text)
        _run("nmcli", "connection", "import", "type", "wireguard", "file", str(config))
    _run("nmcli", "connection", "modify", name, "connection.autoconnect", "no")
    down(name, quiet=True)
    folder = STATE / "vpn"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({"endpoints": endpoints}))
    return name


def up(name: str) -> None:
    _get(name)
    _run("nmcli", "connection", "up", name)


def down(name: str, quiet: bool = False) -> None:
    try:
        _run("nmcli", "connection", "down", name)
    except VpnError:
        if not quiet:
            raise


def remove(name: str) -> None:
    _get(name)
    if kill_switch() == name:
        kill_switch_off()
    _run("nmcli", "connection", "delete", name)
    (STATE / "vpn" / f"{name}.json").unlink()


def kill_switch_on(name: str) -> None:
    text = rules(name, _get(name)["endpoints"])
    previous = kill_switch()
    _run("nft", "-f", "-", stdin=text)
    (STATE / "killswitch.nft").write_text(text)
    (STATE / "killswitch.name").write_text(name)
    if previous and previous != name:
        _run("nmcli", "connection", "modify", previous, "connection.autoconnect", "no")
    _run("nmcli", "connection", "modify", name, "connection.autoconnect", "yes")
    up(name)


def kill_switch_off() -> None:
    name = kill_switch()
    (STATE / "killswitch.nft").unlink(missing_ok=True)
    (STATE / "killswitch.name").unlink(missing_ok=True)
    _run("nft", "-f", "-", stdin=f"table inet {TABLE}\ndelete table inet {TABLE}\n")
    if name in _known():
        _run("nmcli", "connection", "modify", name, "connection.autoconnect", "no")
