# Boots AURA next to a small VPN server, and checks what a person would notice.
{ pkgs, ... }:

{
  name = "aura-desktop";

  nodes.vpnserver = {
    networking.firewall.allowedUDPPorts = [ 51820 ];
    environment.systemPackages = [ pkgs.wireguard-tools ];
  };

  nodes.aura =
    { ... }:
    {
      imports = [ ../modules ];
      virtualisation = {
        memorySize = 4096;
        cores = 2;
        diskSize = 8192;
      };
      aura.features = {
        office = false;
        windows-apps = false;
      };
      services.flatpak.enable = false; # there is no internet in here
      # The test network sets these up itself.
      networking.networkmanager.unmanaged = [
        "eth0"
        "eth1"
      ];
      users.users.ada = {
        isNormalUser = true;
        description = "Ada Lovelace";
        password = "ada";
        extraGroups = [
          "wheel"
          "networkmanager"
        ];
      };
      services.displayManager.autoLogin = {
        enable = true;
        user = "ada";
      };
    };

  testScript = ''
    import json

    start_all()
    aura.wait_for_unit("multi-user.target")
    vpnserver.wait_for_unit("multi-user.target")

    with subtest("It calls itself AURA"):
        aura.succeed("grep -x 'NAME=AURA' /etc/os-release || grep -x 'NAME=\"AURA\"' /etc/os-release")

    with subtest("The aura command reads the real machine"):
        status = json.loads(aura.succeed("aura status --json"))
        assert status["kernel"] and status["memory"]["total_mb"] > 3000, status
        aura.succeed("aura features")

    with subtest("The desktop starts and AURA Home welcomes you"):
        aura.wait_until_succeeds("pgrep plasmashell", timeout=300)
        aura.wait_until_succeeds("pgrep -f aura-home", timeout=120)
        aura.sleep(20)
        aura.screenshot("welcome")
        aura.fail("journalctl -b _UID=1000 | grep -F 'Traceback (most recent call last)'")

    with subtest("The desktop looks like AURA"):
        aura.succeed("test -e /run/current-system/sw/share/wallpapers/Aura/metadata.json")
        aura.succeed("grep -q org.aura.desktop /etc/xdg/kdeglobals")

    with subtest("The assistant's timer waits, and its memory is private"):
        aura.succeed("systemctl --user --machine=ada@ is-active aura-routines.timer")
        aura.succeed("su - ada -c 'aura remember I like tea'")
        aura.succeed("su - ada -c 'aura me' | grep -q 'I like tea'")
        assert aura.succeed("stat -c %a /home/ada/.config/aura/profile.json").strip() == "600"

    with subtest("The VPN connects"):
        server_key = vpnserver.succeed("wg genkey | tee /root/key | wg pubkey").strip()
        private = aura.succeed("wg genkey").strip()
        public = aura.succeed(f"echo {private} | wg pubkey").strip()
        vpnserver.succeed(
            "ip link add wg0 type wireguard",
            f"wg set wg0 listen-port 51820 private-key /root/key peer {public} allowed-ips 10.66.0.2/32",
            "ip address add 10.66.0.1/24 dev wg0",
            "ip link set wg0 up",
        )
        address = vpnserver.succeed("ip -4 -o address show eth1 | grep -oP 'inet \\K[0-9.]+' | head -1").strip()
        aura.succeed(f"ping -c1 -W3 {address}")
        config = "\\n".join([
            "[Interface]", f"PrivateKey = {private}", "Address = 10.66.0.2/32",
            "[Peer]", f"PublicKey = {server_key}", "AllowedIPs = 0.0.0.0/0", f"Endpoint = {address}:51820",
        ])
        aura.succeed(f"umask 077; printf '{config}\\n' > /root/home.conf", "aura vpn import /root/home.conf", "aura vpn on home")
        aura.wait_until_succeeds("ping -c1 -W3 10.66.0.1", timeout=30)

    with subtest("The kill switch lets nothing past the VPN"):
        aura.succeed("aura vpn lock home")
        aura.succeed("ping -c1 -W3 10.66.0.1")
        aura.fail(f"ping -c1 -W3 {address}")
        aura.succeed("aura vpn off home")
        aura.fail(f"ping -c1 -W3 {address}")
        aura.fail("ping -c1 -W3 10.66.0.1")

    with subtest("The kill switch survives a restart"):
        aura.shutdown()
        aura.start()
        aura.wait_for_unit("multi-user.target")
        aura.fail(f"ping -c1 -W3 {address}")
        aura.succeed("aura vpn unlock")
        aura.wait_until_succeeds(f"ping -c1 -W3 {address}", timeout=30)
  '';
}
