# Gaming: Steam (with Proton for Windows games), GameMode and a performance overlay.
{ config, lib, pkgs, ... }:

lib.mkIf config.aura.features.gaming {
  nixpkgs.config.allowUnfree = true;
  programs.steam = {
    enable = true;
    gamescopeSession.enable = true;
  };
  programs.gamemode.enable = true;
  hardware.graphics.enable32Bit = true;
  environment.systemPackages = with pkgs; [
    mangohud
    protonup-qt
  ];
}
