# AURA

A desktop operating system built around one person: you. It starts from a USB stick, installs beside Windows or instead of it, and is based on [NixOS](https://nixos.org) 26.11 with the KDE Plasma desktop.

> **Status:** new and lightly tested. Try it in a virtual machine or from the USB stick before you install it, and back up first. The [AURA operating system](.github/workflows/os.yml) workflow builds the image, installs it to a virtual disk and boots the result; check that its latest run passed before you trust an image.

## What you get

**Built around you.** The first time you sign in, AURA asks your name, your colour, what you're into and when your day runs. AURA Home then greets you, holds your tasks, notes, favourite apps and recent files, and the whole desktop takes your colour. It is all kept in one file in your home folder that only you can read.

**An assistant that does things.** Ask for something and it works through the steps: opening apps, finding and organising files, writing documents, searching and reading the web, drafting emails, changing settings.

- You choose whether it works on its own or asks before each change.
- It always asks before it deletes or replaces something, runs a command, changes the system, or opens an address it can't account for.
- It can't see hidden files, such as keys and passwords, or anything outside your home folder, unless you approve a command that does.
- It has no tool for sending messages or spending money.
- It can do things every day at a set time. With nobody there to ask, anything risky is left for you.
- Every step is listed on the Assistant page, and in `aura log`.

It thinks with a small model on your own computer. That is private, but slow and basic on older laptops. You can connect your own Anthropic account to use Claude instead: far more capable, but it costs money, and what the assistant reads is then sent to Anthropic.

**Private by default.** LibreWolf blocks trackers and forgets cookies when closed. DNS is encrypted when the network supports it, each Wi-Fi network sees a different hardware address, and the firewall is on. There is no account and no telemetry. WireGuard VPN is built in, with a kill switch that also covers restarts. You bring the VPN itself, from a provider or your own server.

**The everyday things.** The Linux kernel with extra hardening, and:

| On Windows | On AURA |
| --- | --- |
| File Explorer, Settings, Task Manager | Dolphin, System Settings, System Monitor |
| Edge | LibreWolf |
| Microsoft Store | Discover, with Flathub |
| Office | LibreOffice |
| Mail and Calendar | Thunderbird |
| Paint, Photos, Snipping Tool | KolourPaint, Gwenview, Spectacle |
| Media Player | Haruna, Elisa |
| File History | Vorta (encrypted, scheduled) |
| Windows programs | Many open through Wine, each kept apart |
| System Restore | Every update keeps the previous version; pick it when the computer starts |

Gaming (Steam), developer tools, creative apps, phone link, virtual machines, Tor Browser and NVIDIA drivers are switches on the Features page.

## Get it

Follow [docs/install.md](docs/install.md). To build the image yourself on Linux with Nix:

```bash
scripts/build_iso.sh
scripts/run_qemu.sh     # try it in a virtual machine
```

If you already run NixOS, import `nixosModules.default` from the flake in [nix/](nix/flake.nix).

## The `aura` command

Everything AURA Home does also works from a terminal.

```bash
aura status              # how this computer is doing
aura doctor              # what is wrong and how to fix it
aura update              # update the whole system
aura rollback            # go back to the previous version
aura enable gaming       # switch a feature on
aura ask "tidy my Downloads folder by type"
aura log                 # what the assistant has done
aura vpn import home.conf
aura run setup.exe       # open a Windows program
```

## What it can't do yet

- Some Windows programs don't work in Wine, including Microsoft 365, Adobe apps and many games with anti-cheat.
- `aura update` updates the system and its apps. AURA's own parts (Home, the assistant, these settings) stay at the version you installed.
- The installer needs an internet connection and downloads several gigabytes.
- Secure Boot has to be off.
- The assistant can't use other apps' windows or websites for you, and it doesn't listen or speak.
- Disk encryption is offered by the installer but has not been tested on AURA.

## How it is put together

| Folder | What is in it |
| --- | --- |
| [nix/modules](nix/modules) | The operating system |
| [nix/modules/packages/aura](nix/modules/packages/aura) | AURA Home, the assistant and the `aura` command |
| [nix/installer](nix/installer) | What turns the NixOS installer into AURA's |
| [nix/tests](nix/tests) | Tests that boot, install and use the system in virtual machines |

To work on AURA Home without Linux, run `python tests/dev_server.py` in `nix/modules/packages/aura` (needs Pillow) and open the address it prints. It uses a sample computer and a rehearsed assistant.

### The earlier prototype

`aura.py`, `scripts/`, `crates/` and `sdk/` are the first experiment: a terminal app for Windows with voice control. They are not part of the operating system. The voice app runs with `python aura.py`; much of the Rust code returns made-up values and is kept only for reference. The other pages in [docs](docs) describe that prototype.

## Licence

MIT
