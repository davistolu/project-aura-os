# The graphical installer: upstream's Calamares module, changed to install AURA.
{
  lib,
  calamares-nixos-extensions,
  python3,
  branding,
}:

let
  modules = builtins.path {
    name = "aura-modules";
    path = ../modules;
    filter = path: _: !(lib.hasSuffix ".pyc" path) && baseNameOf path != "__pycache__";
  };
in
calamares-nixos-extensions.overrideAttrs (old: {
  pname = "calamares-aura-extensions";
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 ];

  postInstall = (old.postInstall or "") + ''
    python3 ${./customise.py} \
      $out/lib/calamares/modules/nixos/main.py \
      $out/etc/calamares \
      ${modules}
    cp -r ${./branding} $out/share/calamares/branding/aura
    chmod -R u+w $out/share/calamares/branding/aura
    cp ${branding}/share/icons/hicolor/256x256/apps/aura.png $out/share/calamares/branding/aura/aura.png
  '';
})
