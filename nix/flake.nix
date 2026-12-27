{
  description = "AURA: a personal, private desktop operating system built on NixOS";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      build = modules: nixpkgs.lib.nixosSystem { inherit system modules; };
    in
    {
      # For people who manage their own NixOS configuration.
      nixosModules.default = ./modules;

      nixosConfigurations = {
        aura = build [ ./configuration.nix ];
        live = build [ ./iso.nix ];
      };

      packages.${system} = {
        iso = self.nixosConfigurations.live.config.system.build.isoImage;
        aura = pkgs.callPackage ./modules/packages/aura/package.nix { };
        branding = pkgs.callPackage ./modules/packages/branding/package.nix { };
      };

      checks.${system} = {
        # Boots the desktop in a virtual machine and tries the VPN and its kill switch.
        desktop = pkgs.testers.runNixOSTest ./tests/desktop.nix;
        # Every optional feature must at least build a valid system description.
        features = pkgs.writeText "aura-all-features" (
          builtins.unsafeDiscardStringContext
            (build [
              ./configuration.nix
              {
                aura.features = nixpkgs.lib.genAttrs [
                  "gaming"
                  "developer"
                  "creative"
                  "assistant"
                  "phone"
                  "virtual-machines"
                  "tor"
                  "nvidia"
                  "auto-update"
                ] (_: true);
              }
            ]).config.system.build.toplevel.drvPath
        );
      };
    };
}
