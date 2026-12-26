"""Turn the upstream NixOS installer into the AURA installer.

    customise.py MAIN_PY CONFIG_DIR AURA_MODULES

Every change replaces an exact piece of upstream text and fails if that text is not there
exactly once. When upstream changes, the build stops here instead of producing an
installer that quietly does something else.
"""

import sys
from pathlib import Path


def edit(path: Path, *changes: tuple[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for old, new in changes:
        if text.count(old) != 1:
            sys.exit(f"{path.name}: expected exactly one match, found {text.count(old)}:\n{old}")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8", newline="\n")


def template(name: str, text: str, new: str) -> tuple[str, str]:
    """Replace a whole `name = \"\"\"...\"\"\"` block."""
    start = text.index(f'\n{name} = """\\\n') + 1
    end = text.index('"""\n', start + len(name) + 8) + 4
    return text[start:end], f'{name} = """\\\n{new}"""\n'


# A Windows EFI partition is often only 100 MB, too small for Linux kernels. GRUB keeps just
# itself there, reads kernels from the main partition, and lists Windows in its menu.
BOOT_EFI = """\
  # Start through GRUB, which also offers Windows when it is installed.
  boot.loader.grub.enable = true;
  boot.loader.grub.device = "nodev";
  boot.loader.grub.efiSupport = true;
  boot.loader.grub.useOSProber = true;
  boot.loader.grub.configurationLimit = 10;
  boot.loader.efi.canTouchEfiVariables = true;
  boot.loader.efi.efiSysMountPoint = "/boot/efi";

"""
AUTOLOGIN = """\
  # Sign in without asking for a password.
  services.displayManager.autoLogin.enable = true;
  services.displayManager.autoLogin.user = "@@username@@";

"""


def installer(path: Path, modules: str) -> None:
    text = path.read_text(encoding="utf-8")
    edit(
        path,
        ("      ./hardware-configuration.nix\n    ];\n",
         "      ./hardware-configuration.nix\n      # AURA itself.\n      ./aura\n    ];\n"),
        template("cfgbootefi", text, BOOT_EFI),
        template("cfgautologintty", text, AUTOLOGIN),
        template("cfgfirefox", text, ""),  # AURA brings its own browser
        ("        cfg += cfgbootefi\n",
         "        cfg += cfgbootefi\n"
         "        if root_is_btrfs:\n"
         "            cfg += '  boot.loader.grub.fsIdentifier = \"provided\";\\n\\n'\n"),
        # GRUB unlocks an encrypted disk on EFI computers too, so both need the key file.
        ('    if fw_type != "efi" and (\n', "    if (\n"),
        ('"hostname", "nixos")', '"hostname", "aura")'),
        ("    cfg += cfgtail\n",
         "    # Windows keeps the clock in local time. Doing the same stops the two from fighting over it.\n"
         "    if subprocess.run(\n"
         '        ["pkexec", "test", "-d", root_mount_point + "/boot/efi/EFI/Microsoft"]\n'
         "    ).returncode == 0:\n"
         '        cfg += "  # Agree with Windows about the time.\\n  time.hardwareClockInLocalTime = true;\\n\\n"\n\n'
         "    cfg += cfgtail\n"),
        ("    # Write the configuration.nix file\n",
         "    # AURA's own modules live next to it, so the system can rebuild itself.\n"
         "    libcalamares.utils.host_env_process_output(\n"
         f'        ["cp", "-rLT", "--no-preserve=mode,ownership", "{modules}", root_mount_point + "/etc/nixos/aura"],\n'
         "        None,\n"
         "    )\n\n"
         "    # Write the configuration.nix file\n"),
        ('_("Installing NixOS.")', '"Installing AURA."'),
        ('_("Installing NixOS")', '"Installing AURA"'),
        ('_("Generating NixOS configuration")', '"Writing your settings"'),
    )
    changed = path.read_text(encoding="utf-8").replace('_("Configuring NixOS")', '"Preparing AURA"')
    path.write_text(changed, encoding="utf-8", newline="\n")
    compile(changed, str(path), "exec")


def settings(folder: Path) -> None:
    edit(folder / "settings.conf",
         ("  - packagechooser\n", ""),  # there is one desktop, so there is nothing to choose
         ("\nbranding: nixos\n", "\nbranding: aura\n"),
         ("prompt-install: false", "prompt-install: true"))
    edit(folder / "modules/partition.conf",
         ('    mountPoint: "/boot"\n', '    mountPoint: "/boot/efi"\n'),
         ("    recommendedSize: 1GiB\n", "    recommendedSize: 300MiB\n"),
         ("    - ext4\n    - btrfs\n    - xfs\n    - f2fs\n", "    - ext4\n    - btrfs\n"))
    edit(folder / "modules/welcome.conf",
         ("showReleaseNotesUrl: true", "showReleaseNotesUrl: false"),
         ("requiredStorage: 10\n", "requiredStorage: 30\n"),
         ("requiredRam: 3.0\n", "requiredRam: 3.5\n"))


if __name__ == "__main__":
    main_py, config, aura_modules = sys.argv[1:]
    installer(Path(main_py), aura_modules)
    settings(Path(config))
