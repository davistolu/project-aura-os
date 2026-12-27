# Optional features. The `aura` tool and AURA Home switch them in aura-settings.json;
# anything set in configuration.nix wins over that file.
{ config, lib, pkgs, ... }:

let
  settingsFile = ../aura-settings.json;
  saved =
    if builtins.pathExists settingsFile then
      (builtins.fromJSON (builtins.readFile settingsFile)).features or { }
    else
      { };
  feature =
    default: description:
    lib.mkOption {
      type = lib.types.bool;
      inherit default description;
    };
  cfg = config.aura.features;
in
{
  # Keep these names and defaults in step with packages/aura/aura_os/features.py (tests check it).
  options.aura.features = {
    office = feature true "LibreOffice.";
    windows-apps = feature true "Open Windows programs through Wine.";
    gaming = feature false "Steam, GameMode and MangoHud.";
    developer = feature false "Developer tools and containers.";
    creative = feature false "Image, vector, video and audio editors.";
    assistant = feature false "A private AI assistant that runs on this computer.";
    phone = feature false "KDE Connect phone link.";
    virtual-machines = feature false "Virtual machines with virt-manager.";
    tor = feature false "Tor Browser.";
    nvidia = feature false "The proprietary NVIDIA driver.";
    auto-update = feature false "Prepare updates daily, to apply at the next restart.";
  };

  config = lib.mkMerge [
    { aura.features = lib.mapAttrs (_: lib.mkOverride 900) saved; }

    (lib.mkIf cfg.office {
      environment.systemPackages = [
        pkgs.libreoffice-qt
        pkgs.hunspell
        pkgs.hunspellDicts.en_US
        pkgs.hunspellDicts.en_GB-ise
      ];
    })

    (lib.mkIf cfg.developer {
      virtualisation.podman = {
        enable = true;
        dockerCompat = true;
        defaultNetwork.settings.dns_enabled = true;
      };
      programs.direnv.enable = true;
      environment.systemPackages = with pkgs; [
        vscodium
        gh
        jq
        ripgrep
        python3
        nodejs
        gcc
        gnumake
      ];
    })

    (lib.mkIf cfg.creative {
      environment.systemPackages = with pkgs; [
        krita
        inkscape
        kdePackages.kdenlive
        audacity
      ];
    })

    (lib.mkIf cfg.phone { programs.kdeconnect.enable = true; })

    (lib.mkIf cfg.virtual-machines {
      virtualisation.libvirtd.enable = true;
      programs.virt-manager.enable = true;
      # Everyone who can already administer this computer can also run virtual machines.
      security.polkit.extraConfig = ''
        polkit.addRule(function(action, subject) {
          if (action.id == "org.libvirt.unix.manage" && subject.isInGroup("wheel") && subject.active) {
            return polkit.Result.YES;
          }
        });
      '';
    })

    (lib.mkIf cfg.tor { environment.systemPackages = [ pkgs.tor-browser ]; })

    (lib.mkIf cfg.nvidia {
      nixpkgs.config.allowUnfree = true;
      services.xserver.videoDrivers = [ "nvidia" ];
      hardware.nvidia.open = lib.mkOverride 900 true;
    })

    (lib.mkIf cfg.auto-update {
      system.autoUpgrade = {
        enable = true;
        operation = "boot"; # never change a running desktop underneath its user
        dates = "daily";
        randomizedDelaySec = "45min";
      };
    })
  ];
}
