# Hardware support for ordinary PCs and laptops.
{ config, lib, pkgs, ... }:
{
  hardware = {
    enableRedistributableFirmware = true;
    bluetooth.enable = lib.mkDefault true;
    graphics = {
      enable = true;
      # Video decoding on Intel graphics from Broadwell (2014) onwards.
      extraPackages = [ pkgs.intel-media-driver ];
    };
    sane.enable = lib.mkDefault true; # scanners
  };

  services.fwupd.enable = lib.mkDefault true; # firmware updates, through the app store
  services.thermald.enable = lib.mkDefault pkgs.stdenv.hostPlatform.isx86_64;

  security.rtkit.enable = true;
  services.pulseaudio.enable = false;
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;
  };
}
