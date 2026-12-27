# Windows programs: double-click an .exe or .msi and it opens through Wine.
{ config, lib, pkgs, ... }:

let
  opener = pkgs.makeDesktopItem {
    name = "aura-windows-app";
    desktopName = "Windows program";
    exec = "aura run %f";
    icon = "aura";
    noDisplay = true;
    mimeTypes = [
      "application/x-ms-dos-executable"
      "application/vnd.microsoft.portable-executable"
      "application/x-msdownload"
      "application/x-msi"
    ];
  };
in
lib.mkIf config.aura.features.windows-apps {
  hardware.graphics.enable32Bit = true;
  environment.systemPackages = [
    pkgs.wineWow64Packages.full
    pkgs.winetricks
    opener
  ];
  xdg.mime.defaultApplications = lib.genAttrs [
    "application/x-ms-dos-executable"
    "application/vnd.microsoft.portable-executable"
    "application/x-msdownload"
    "application/x-msi"
  ] (_: "aura-windows-app.desktop");
}
