# The AURA operating system, as one NixOS module.
#
# The installer copies this folder to /etc/nixos/aura, so it must work with a plain
# nixpkgs channel: no flake inputs, and no paths outside this folder except the
# optional settings file that the `aura` tool writes next to it.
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
