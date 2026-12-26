# Privacy: browser, VPN, encrypted DNS and a network identity that is hard to follow.
{ config, lib, pkgs, ... }:
{
  # LibreWolf is Firefox without telemetry, with an ad blocker and strict defaults.
  environment.systemPackages = [
    pkgs.librewolf
    pkgs.wireguard-tools
    pkgs.nftables
  ];
  xdg.mime.defaultApplications =
    lib.genAttrs
      [
        "text/html"
        "application/xhtml+xml"
        "x-scheme-handler/http"
        "x-scheme-handler/https"
      ]
      (_: "librewolf.desktop");

  networking.firewall.enable = true;

  networking.networkmanager = {
    dns = "systemd-resolved";
    wifi = {
      scanRandMacAddress = true;
      # A different address for each network, but a steady one within it, so that
      # hotel and campus sign-ins still work.
      macAddress = lib.mkOverride 900 "stable-ssid";
    };
    plugins = [ pkgs.networkmanager-openvpn ];
    settings.connection."ipv6.ip6-privacy" = 2;
  };

  services.resolved = {
    enable = true;
    # "opportunistic" encrypts whenever the DNS server can, and never breaks a network that can't.
    settings.Resolve = {
      DNSOverTLS = lib.mkOverride 900 "opportunistic";
      LLMNR = lib.mkOverride 900 "false"; # it announces the names you look up to the local network
    };
  };

  # `aura vpn lock` saves its rules here. They load before any network connection exists.
  systemd.services.aura-killswitch = {
    description = "AURA VPN kill switch";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-pre.target" ];
    before = [ "network-pre.target" ];
    unitConfig = {
      ConditionPathExists = "/var/lib/aura/killswitch.nft";
      DefaultDependencies = false;
      RequiresMountsFor = "/var/lib/aura";
    };
    after = [ "local-fs.target" ];
    # An update must never open the network by restarting this.
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${pkgs.nftables}/bin/nft -f /var/lib/aura/killswitch.nft";
    };
  };
}
