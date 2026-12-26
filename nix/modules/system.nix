# The base: identity, kernel, updates, storage and everyday services.
{ config, lib, pkgs, ... }:

let
  aura = pkgs.callPackage ./packages/aura/package.nix { };
  branding = pkgs.callPackage ./packages/branding/package.nix { };
in
{
  # NAME changes and ID stays "nixos", so software that checks for NixOS keeps working.
  system.nixos.distroName = "AURA";

  boot = {
    kernel.sysctl = {
      # Hide kernel internals from ordinary programs, and close old attack routes.
      "kernel.kptr_restrict" = lib.mkDefault 2;
      "kernel.dmesg_restrict" = lib.mkDefault 1;
      "kernel.unprivileged_bpf_disabled" = lib.mkDefault 1;
      "net.core.bpf_jit_harden" = lib.mkDefault 2;
      "kernel.yama.ptrace_scope" = lib.mkDefault 1;
      "kernel.kexec_load_disabled" = lib.mkDefault 1;
      "fs.protected_fifos" = lib.mkDefault 2;
      "fs.protected_regular" = lib.mkDefault 2;
      "net.ipv4.conf.all.accept_redirects" = lib.mkDefault 0;
      "net.ipv4.conf.default.accept_redirects" = lib.mkDefault 0;
      "net.ipv6.conf.all.accept_redirects" = lib.mkDefault 0;
      "net.ipv6.conf.default.accept_redirects" = lib.mkDefault 0;
      "net.ipv4.conf.all.send_redirects" = lib.mkDefault 0;
    };
    # Network protocols almost nobody uses and that keep having security holes.
    blacklistedKernelModules = [
      "dccp"
      "sctp"
      "rds"
      "tipc"
    ];
    # Read Windows disks, as well as everything Linux.
    supportedFilesystems = [ "ntfs" ];
    tmp.cleanOnBoot = lib.mkDefault true;
    plymouth = {
      enable = lib.mkDefault true;
      logo = "${branding}/share/icons/hicolor/48x48/apps/aura.png";
    };
    loader.grub = {
      splashImage = "${branding}/share/aura/boot.png";
      backgroundColor = lib.mkDefault "#0b1a18";
    };
    kernelParams = [
      "quiet"
      "splash"
    ];
  };

  security.apparmor.enable = lib.mkDefault true;

  nix = {
    settings = {
      experimental-features = [
        "nix-command"
        "flakes"
      ];
      auto-optimise-store = lib.mkDefault true;
    };
    # Updates and rebuilds should never make the desktop stutter.
    daemonCPUSchedPolicy = lib.mkDefault "idle";
    daemonIOSchedClass = lib.mkDefault "idle";
  };

  zramSwap.enable = lib.mkDefault true;
  services.fstrim.enable = lib.mkDefault true;
  services.smartd.enable = lib.mkDefault false;

  networking.networkmanager.enable = true;

  services.printing.enable = lib.mkDefault true;
  services.avahi = {
    enable = lib.mkDefault true;
    nssmdns4 = lib.mkDefault true;
    openFirewall = lib.mkDefault false; # finds printers, without announcing this computer
    publish.enable = lib.mkDefault false;
  };

  environment.systemPackages = [
    aura
    branding
    pkgs.git
    pkgs.nano
    pkgs.unzip
    pkgs.p7zip
  ];
}
