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
      "kernel.kptr_restrict" = lib.mkOverride 900 2;
      "kernel.dmesg_restrict" = lib.mkOverride 900 1;
      "kernel.unprivileged_bpf_disabled" = lib.mkOverride 900 1;
      "net.core.bpf_jit_harden" = lib.mkOverride 900 2;
      "kernel.yama.ptrace_scope" = lib.mkOverride 900 1;
      "kernel.kexec_load_disabled" = lib.mkOverride 900 1;
      "fs.protected_fifos" = lib.mkOverride 900 2;
      "fs.protected_regular" = lib.mkOverride 900 2;
      "net.ipv4.conf.all.accept_redirects" = lib.mkOverride 900 0;
      "net.ipv4.conf.default.accept_redirects" = lib.mkOverride 900 0;
      "net.ipv6.conf.all.accept_redirects" = lib.mkOverride 900 0;
      "net.ipv6.conf.default.accept_redirects" = lib.mkOverride 900 0;
      "net.ipv4.conf.all.send_redirects" = lib.mkOverride 900 0;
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
    tmp.cleanOnBoot = lib.mkOverride 900 true;
    plymouth = {
      enable = lib.mkOverride 900 true;
      logo = "${branding}/share/icons/hicolor/48x48/apps/aura.png";
    };
    loader.grub = {
      splashImage = "${branding}/share/aura/boot.png";
      backgroundColor = lib.mkOverride 900 "#0b1a18";
    };
    kernelParams = [
      "quiet"
      "splash"
    ];
  };

  security.apparmor.enable = lib.mkOverride 900 true;

  nix = {
    settings = {
      experimental-features = [
        "nix-command"
        "flakes"
      ];
      auto-optimise-store = lib.mkOverride 900 true;
    };
    # Updates and rebuilds should never make the desktop stutter.
    daemonCPUSchedPolicy = lib.mkOverride 900 "idle";
    daemonIOSchedClass = lib.mkOverride 900 "idle";
  };

  zramSwap.enable = lib.mkOverride 900 true;
  services.fstrim.enable = lib.mkOverride 900 true;
  services.smartd.enable = lib.mkOverride 900 false;

  networking.networkmanager.enable = true;

  services.printing.enable = lib.mkOverride 900 true;
  services.avahi = {
    enable = lib.mkOverride 900 true;
    nssmdns4 = lib.mkOverride 900 true;
    openFirewall = lib.mkOverride 900 false; # finds printers, without announcing this computer
    publish.enable = lib.mkOverride 900 false;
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
