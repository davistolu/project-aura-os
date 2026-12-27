# An example of an installed AURA system, much like the one the installer writes.
# On a real computer this is /etc/nixos/configuration.nix, next to the `aura` folder.
{ ... }:
{
  imports = [ ./modules ];

  # On a real computer, `nixos-generate-config` finds these.
  fileSystems."/" = {
    device = "/dev/disk/by-label/aura";
    fsType = "ext4";
  };
  fileSystems."/boot/efi" = {
    device = "/dev/disk/by-label/EFI";
    fsType = "vfat";
  };

  boot.loader.grub = {
    enable = true;
    device = "nodev";
    efiSupport = true;
    useOSProber = true;
    configurationLimit = 10;
  };
  boot.loader.efi = {
    canTouchEfiVariables = true;
    efiSysMountPoint = "/boot/efi";
  };

  networking.hostName = "aura";

  users.users.me = {
    isNormalUser = true;
    description = "Me";
    extraGroups = [
      "networkmanager"
      "wheel"
    ];
    # Set yours with `passwd`.
  };

  system.stateVersion = "26.11";
}
