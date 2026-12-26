# The AURA operating system, as one NixOS module.
#
# The installer copies this folder to /etc/nixos/aura, so it must work with a plain
# nixpkgs channel: no flake inputs, and no paths outside this folder except the
# optional settings file that the `aura` tool writes next to it.
#
# AURA's own defaults use `lib.mkOverride 900`: stronger than NixOS's defaults (1000), which
# would otherwise clash with them, and weaker than anything set in configuration.nix (100).
{ ... }:
{
  imports = [
    ./system.nix
    ./features.nix
    ./desktop.nix
    ./privacy.nix
    ./hardware.nix
    ./windows-apps.nix
    ./gaming.nix
    ./assistant.nix
  ];
}
