"""`aura`: look after this computer from a terminal."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, assistant, features, look, vpn
from .agent import Agent, Log
from .profile import Profile
from .system import Machine, doctor
from .tools import ToolError

SELF = "/run/current-system/sw/bin/aura"
MARK = {"ok": "ok  ", "warn": "WARN", "unknown": "?   "}


def as_root(argv: list[str]) -> None:
    """Continue as root, or re-run this command through sudo."""
    if os.geteuid() == 0:
        # sudo and pkexec do not carry over what channel-based rebuilds need.
        os.environ["HOME"] = "/root"
        os.environ.setdefault("NIX_PATH", ":".join((
            "nixpkgs=/nix/var/nix/profiles/per-user/root/channels/nixos",
            "nixos-config=/etc/nixos/configuration.nix",
            "/nix/var/nix/profiles/per-user/root/channels",
        )))
        os.environ["PATH"] = "/run/wrappers/bin:/run/current-system/sw/bin:" + os.environ.get("PATH", "")
        return
    os.execvp("sudo", ["sudo", SELF, *argv])


def step(message: str, *command: str) -> int:
    print(f"\n{message}", flush=True)
    return subprocess.run(command).returncode


def cmd_status(args) -> int:
    s = Machine().snapshot()
    if args.json:
        print(json.dumps(s, indent=2))
        return 0
    cpu, memory, disk, battery = s["cpu"], s["memory"], s["disk"], s["battery"]
    current = next((g for g in s["generations"] if g["current"]), None)
    uptime = s["uptime_seconds"]
    rows = [
        ("System", s["os"]), ("Kernel", s["kernel"]),
        ("Version", f"{current['number']}, built {current['built']}" if current else None),
        ("Up for", f"{uptime // 3600} h {uptime % 3600 // 60} min" if uptime is not None else None),
        ("Processor", cpu["model"]),
        ("CPU load", f"{cpu['usage_percent']}%" if cpu["usage_percent"] is not None else None),
        ("CPU temp", f"{cpu['temperature_c']} C" if cpu["temperature_c"] is not None else None),
        ("Memory", f"{memory['used_mb']} of {memory['total_mb']} MB used" if memory else None),
        ("Disk", f"{disk['free_gb']} of {disk['total_gb']} GB free" if disk else None),
        ("Battery", f"{battery['percent']}%, {battery['status']}" if battery else None),
    ]
    for label, value in rows:
        if value is not None:
            print(f"{label:<11}{value}")
    if s["reboot_needed"]:
        print("\nAn update is waiting for a restart.")
    return 0


def cmd_doctor(args) -> int:
    results = doctor()
    for result in results:
        print(f"[{MARK[result['state']]}] {result['name']}: {result['detail']}")
    return 1 if any(r["state"] == "warn" for r in results) else 0


def cmd_update(args) -> int:
    as_root(["update", *(["--on-restart"] if args.on_restart else [])])
    if step("Checking for updates", "nix-channel", "--update"):
        print("Could not download the update list. Nothing was changed.", file=sys.stderr)
        return 1
    if step("Building the updated system", "nixos-rebuild", "boot" if args.on_restart else "switch"):
        print("The update did not complete. `aura rollback` returns to the previous version.", file=sys.stderr)
        return 1
    print("\nUpdated. Restart to finish." if Machine().reboot_needed() else "\nUp to date.")
    return 0


def cmd_rollback(args) -> int:
    as_root(["rollback"])
    return step("Returning to the previous version", "nixos-rebuild", "switch", "--rollback")


def cmd_repair_boot(args) -> int:
    as_root(["repair-boot"])
    return step("Rewriting the boot menu", "nixos-rebuild", "boot")


def cmd_generations(args) -> int:
    found = Machine().generations()
    for g in found:
        print(f"{g['number']:>4}  {g['built']}{'  current' if g['current'] else ''}")
    return 0 if found else 1


def cmd_clean(args) -> int:
    as_root(["clean", "--keep-days", str(args.keep_days)])
    code = step(f"Removing versions older than {args.keep_days} days",
                "nix-collect-garbage", "--delete-older-than", f"{args.keep_days}d")
    # Old kernels stay in /boot until the menu is rewritten.
    return code or step("Tidying the boot menu", "/run/current-system/bin/switch-to-configuration", "boot")


def cmd_features(args) -> int:
    state = features.load()
    for name, (_, description, _) in features.FEATURES.items():
        print(f"{'on ' if state[name] else 'off'}  {name:<14}{description}")
    return 0


def set_feature(name: str, enabled: bool) -> int:
    as_root(["enable" if enabled else "disable", name])
    title = features.FEATURES[name][0]
    previous = features.save(name, enabled)
    if step(f"Turning {title} {'on' if enabled else 'off'}", "nixos-rebuild", "switch"):
        features.restore(previous)
        print("That did not work, so the setting was put back.", file=sys.stderr)
        return 1
    print(f"\n{title} is {'on' if enabled else 'off'}.")
    return 0


def prefix_for(program: Path) -> Path:
    """Each Windows program gets its own private Windows folder."""
    name = re.sub(r"[^a-z0-9]+", "-", program.stem.lower()).strip("-") or "app"
    return Path.home() / ".local/share/aura/windows" / name


def cmd_run(args) -> int:
    program = Path(args.program).expanduser().resolve()
    if not program.is_file():
        print(f"No such file: {program}", file=sys.stderr)
        return 1
    if not shutil.which("wine"):
        print("Windows app support is off. Turn it on with `aura enable windows-apps`.", file=sys.stderr)
        return 1
    prefix = Path(args.prefix).expanduser() if args.prefix else prefix_for(program)
    prefix.mkdir(parents=True, exist_ok=True)
    command = ["wine", "msiexec", "/i", str(program)] if program.suffix.lower() == ".msi" else ["wine", str(program)]
    return subprocess.run([*command, *args.arguments], env={**os.environ, "WINEPREFIX": str(prefix)},
                          cwd=program.parent).returncode


def cmd_vpn(args) -> int:
    action, name = args.action, getattr(args, "name", None)
    try:
        if action == "list":
            state = vpn.status()
            for c in state["connections"]:
                locked = "  kill switch" if state["kill_switch"] == c["name"] else ""
                print(f"{'on ' if c['connected'] else 'off'}  {c['name']}{locked}")
            if not state["connections"]:
                print("No VPN yet. Get a WireGuard file from your provider, then: aura vpn import FILE")
        elif action == "import":
            file = Path(args.file).expanduser().resolve()
            as_root(["vpn", "import", str(file), *(["--name", name] if name else [])])
            print(f"Added. Connect with: aura vpn on {vpn.add(file, name)}")
        elif action == "on":
            vpn.up(name)
            print(f"{name} is on.")
        elif action == "off":
            vpn.down(name)
            print(f"{name} is off." + (" The kill switch is still blocking other traffic."
                                       if vpn.kill_switch() == name else ""))
        elif action == "remove":
            as_root(["vpn", "remove", name])
            vpn.remove(name)
            print(f"{name} was removed.")
        elif action == "lock":
            as_root(["vpn", "lock", name])
            vpn.kill_switch_on(name)
            print(f"Kill switch on: nothing leaves this computer except through {name}.")
        elif action == "unlock":
            as_root(["vpn", "unlock"])
            vpn.kill_switch_off()
            print("Kill switch off.")
        return 0
    except (vpn.VpnError, OSError) as error:
        print(error, file=sys.stderr)
        return 1


def system_change(arguments: list[str]) -> str:
    """Run an `aura` command as administrator for the assistant. sudo asks for the password."""
    code = subprocess.run(["sudo", SELF, *arguments]).returncode
    if code:
        raise ToolError(f"It did not finish (code {code}).")
    return "Finished."


def confirm(what: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(f"\n{what}\n\nAllow this? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def show_step(step: dict) -> None:
    if step["state"] in ("done", "failed", "declined"):
        print(f"  {step['state']:<9}{step['what'].splitlines()[0]}", file=sys.stderr, flush=True)


def cmd_ask(args) -> int:
    agent = Agent(Profile(), Machine(), system_change, confirm, on_step=show_step)
    try:
        print(agent.run(" ".join(args.goal)))
        return 0
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130
    except (assistant.Unavailable, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


def cmd_routines(args) -> int:
    """Run by a timer every few minutes. Nobody is asked anything, so risky steps are declined."""
    profile, log, any_failed = Profile(), Log(), False
    for routine in profile.due_routines():
        failed = False
        try:
            answer = Agent(profile, Machine(), system_change, lambda what: False, log, alone=True).run(routine["text"])
        except Exception as error:  # one broken routine must not stop the others
            failed, answer = True, str(error)
        log.add(goal=routine["text"][:200], what="Daily routine", outcome="failed" if failed else "done",
                result=answer[:4000], alone=True)
        any_failed |= failed
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "--app-name=AURA", routine["text"][:80], answer[:400]])
    return 1 if any_failed else 0


def cmd_log(args) -> int:
    for entry in reversed(Log().recent(args.last)):
        what = entry["what"].splitlines()[0] if entry["what"] else ""
        print(f"{entry['at'].replace('T', ' ')}  {entry['outcome']:<9}{what}")
    return 0


def cmd_claude(args) -> int:
    profile = Profile()
    if args.action == "disconnect":
        assistant.forget_key()
        profile.update({"brain": "local"})
        print("Disconnected. The assistant now thinks on this computer only.")
        return 0
    print("Claude is far more capable than the model on this computer. While it is connected, what the\n"
          "assistant reads (your profile, and files and pages it opens) is sent to Anthropic, which keeps\n"
          "it for 30 days, and each request is billed to your own Anthropic account.\n")
    try:
        key = getpass.getpass("API key, or press Enter if you signed in with `ant auth login`: ")
        if key.strip():
            assistant.save_key(key)
    except (ValueError, EOFError) as error:
        print(error or "Nothing was changed.", file=sys.stderr)
        return 1
    profile.update({"brain": "claude"})
    print("Connected.")
    return 0


def cmd_remember(args) -> int:
    Profile().remember(" ".join(args.text))
    print("Remembered.")
    return 0


def cmd_me(args) -> int:
    profile = Profile()
    print(profile.greeting() + ".")
    print(profile.day_line())
    print(f"\n{profile.describe()}\n\nKept in {profile.path}")
    return 0


def cmd_look(args) -> int:
    profile = Profile()
    changes = {k: v for k, v in (("accent", args.accent), ("mode", args.mode)) if v}
    try:
        profile.update(changes)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    problems = look.apply(profile)
    print("\n".join(problems) if problems else "Applied.")
    return 1 if problems else 0


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(prog="aura", description="Look after this computer, and make it yours.")
    main_parser.add_argument("--version", action="version", version=__version__)
    commands = main_parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, handler, help_text):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(handler=handler)
        return sub

    command("status", cmd_status, "show how this computer is doing").add_argument("--json", action="store_true")
    command("doctor", cmd_doctor, "check for problems and how to fix them")
    command("update", cmd_update, "update the whole system").add_argument(
        "--on-restart", action="store_true", help="prepare the update and apply it at the next restart")
    command("rollback", cmd_rollback, "go back to the previous system version")
    command("generations", cmd_generations, "list the system versions you can go back to")
    command("clean", cmd_clean, "delete old system versions to free space").add_argument(
        "--keep-days", type=int, default=14, metavar="DAYS")
    command("repair-boot", cmd_repair_boot, "rewrite the boot menu, including Windows")
    command("features", cmd_features, "list optional features")
    for name, enabled in (("enable", True), ("disable", False)):
        command(name, lambda a, e=enabled: set_feature(a.feature, e), f"{name} a feature").add_argument(
            "feature", choices=features.FEATURES)
    run = command("run", cmd_run, "open a Windows program (.exe or .msi)")
    run.add_argument("--prefix", help="use this Windows folder, to share it between programs")
    run.add_argument("program")
    run.add_argument("arguments", nargs=argparse.REMAINDER)
    vpn_actions = command("vpn", cmd_vpn, "connect to a WireGuard VPN").add_subparsers(
        dest="action", required=True, metavar="ACTION")
    vpn_actions.add_parser("list", help="show your VPNs")
    add = vpn_actions.add_parser("import", help="add a WireGuard .conf file")
    add.add_argument("file")
    add.add_argument("--name")
    for action, text in (("on", "connect"), ("off", "disconnect"), ("remove", "delete a VPN"),
                         ("lock", "kill switch: block all traffic outside this VPN")):
        vpn_actions.add_parser(action, help=text).add_argument("name")
    vpn_actions.add_parser("unlock", help="turn the kill switch off")
    command("ask", cmd_ask, "have the assistant answer or do something").add_argument("goal", nargs="+")
    command("log", cmd_log, "show what the assistant has done").add_argument("--last", type=int, default=50)
    command("routines", cmd_routines, "run the assistant's daily routines that are due")
    command("claude", cmd_claude, "let Claude do the assistant's thinking").add_argument(
        "action", choices=("connect", "disconnect"))
    command("remember", cmd_remember, "have the assistant remember something about you").add_argument("text", nargs="+")
    command("me", cmd_me, "show everything AURA knows about you")
    style = command("look", cmd_look, "apply your colour and wallpaper")
    style.add_argument("--accent", metavar="#RRGGBB")
    style.add_argument("--mode", choices=("dark", "light"))
    return main_parser


def main() -> None:
    args = parser().parse_args()
    if getattr(args, "keep_days", 0) < 0:
        parser().error("--keep-days cannot be negative")
    sys.exit(args.handler(args))


if __name__ == "__main__":
    main()
