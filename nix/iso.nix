# The live USB image: try AURA without changing anything, then install it from the desktop.
{
  config,
  lib,
  pkgs,
  modulesPath,
  ...
}:

let
  branding = pkgs.callPackage ./modules/packages/branding/package.nix { };
  boot = "${branding}/share/aura/boot.png";
in
{
  imports = [
    "${modulesPath}/installer/cd-dvd/installation-cd-graphical-calamares.nix"
    ./modules
  ];

  nixpkgs.overlays = [
    (final: prev: {
      calamares-nixos-extensions = final.callPackage ./installer/package.nix {
        inherit (prev) calamares-nixos-extensions;
        inherit branding;
      };
    })
  ];

  image.baseName = lib.mkForce "aura-${config.system.nixos.release}-x86_64";
  isoImage = {
    volumeID = "AURA_LIVE";
    efiSplashImage = boot;
    grubTheme = null;
  };

  # Installed systems get these; leaving them out keeps the download smaller.
  aura.features = {
    office = false;
    windows-apps = false;
  };
  environment.plasma6.excludePackages = [ pkgs.kdePackages.plasma-workspace-wallpapers ];
  environment.defaultPackages = lib.mkForce [
    pkgs.gparted
    pkgs.rsync
  ];

  services.displayManager.autoLogin = {
    enable = true;
    user = "nixos";
  };
  # Nothing you'd tell AURA about yourself survives a live session, so don't ask.
  environment.etc."xdg/autostart/aura-first-run.desktop".enable = false;

  systemd.tmpfiles.settings."10-aura-live" = {
    "/home/nixos/Desktop".d = {
      user = "nixos";
      group = "users";
      mode = "0755";
    };
    "/home/nixos/Desktop/install.desktop"."L+".argument =
      "${pkgs.calamares-nixos}/share/applications/calamares.desktop";
  };
}
