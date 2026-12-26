# The desktop: Plasma on Wayland, dressed as AURA, with the everyday apps.
{ config, lib, pkgs, ... }:
{
  services.desktopManager.plasma6.enable = true;
  services.displayManager.plasma-login-manager.enable = true;

  # Every new account starts from the AURA theme; whatever its owner changes, wins.
  environment.etc."xdg/kdeglobals".text = ''
    [KDE]
    LookAndFeelPackage=org.aura.desktop
  '';

  # Welcomes each person the first time they sign in, then stays out of the way.
  environment.etc."xdg/autostart/aura-first-run.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Set up AURA
    Exec=aura-home --first-run
    OnlyShowIn=KDE;
  '';

  # The app store: Flathub apps through Discover.
  services.flatpak.enable = lib.mkOverride 900 true;
  systemd.services.aura-flathub = lib.mkIf config.services.flatpak.enable {
    description = "Add the Flathub app store";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ];
    unitConfig.ConditionPathExists = "!/var/lib/aura/flathub-added";
    path = [ config.services.flatpak.package ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "aura";
      Restart = "on-failure";
      RestartSec = "5min";
    };
    script = ''
      flatpak remote-add --system --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
      # Only once: if you remove Flathub later, it stays removed.
      touch /var/lib/aura/flathub-added
    '';
  };

  programs.partition-manager.enable = lib.mkOverride 900 true;
  programs.kde-pim.enable = lib.mkOverride 900 false;

  # Files, settings, terminal, screenshots, archives, photos, documents, music, text editor
  # and task manager come with Plasma; these fill the rest of an everyday computer.
  environment.systemPackages =
    (with pkgs.kdePackages; [
      kcalc # calculator
      kclock # clock, alarms and timers
      kolourpaint # paint
      kcharselect # symbols
      filelight # what is using the disk
      krdc # remote desktop
      kweather
      kamoso # camera
      ksystemlog
      isoimagewriter # write USB sticks
    ])
    ++ [
      pkgs.haruna # video player
      pkgs.thunderbird # mail and calendar
      pkgs.vorta # encrypted, scheduled backups
    ];

  fonts.packages = with pkgs; [
    noto-fonts
    noto-fonts-cjk-sans
    noto-fonts-color-emoji
    liberation_ttf # same widths as Arial, Times New Roman and Courier New
    carlito # same widths as Calibri
  ];

  environment.sessionVariables.NIXOS_OZONE_WL = "1"; # Chromium and Electron apps use Wayland
}
