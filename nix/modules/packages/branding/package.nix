# AURA's icon, desktop theme, wallpaper and boot picture. All pictures are drawn at build time.
{
  lib,
  stdenvNoCC,
  librsvg,
  python3,
}:

stdenvNoCC.mkDerivation {
  pname = "aura-branding";
  version = "1.0.0";
  src = ./.;

  nativeBuildInputs = [
    librsvg
    (python3.withPackages (p: [ p.pillow ]))
  ];

  buildPhase = ''
    runHook preBuild
    export PYTHONPATH=${../aura} PYTHONDONTWRITEBYTECODE=1 HOME=$TMPDIR
    python - <<'EOF'
    from pathlib import Path
    from aura_os.look import ACCENT, wallpaper
    wallpaper(Path("light.jpg"), ACCENT, "light")
    wallpaper(Path("dark.jpg"), ACCENT, "dark")
    wallpaper(Path("boot.png"), ACCENT, "dark", (1024, 768))
    EOF
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    icons=$out/share/icons/hicolor
    install -Dm644 aura.svg $icons/scalable/apps/aura.svg
    for size in 32 48 64 128 256; do
      mkdir -p $icons/''${size}x$size/apps
      rsvg-convert -w $size -h $size aura.svg -o $icons/''${size}x$size/apps/aura.png
    done
    install -Dm644 boot.png $out/share/aura/boot.png

    mkdir -p $out/share/plasma/look-and-feel
    cp -r look-and-feel $out/share/plasma/look-and-feel/org.aura.desktop

    paper=$out/share/wallpapers/Aura
    install -Dm644 light.jpg $paper/contents/images/2560x1440.jpg
    install -Dm644 dark.jpg $paper/contents/images_dark/2560x1440.jpg
    echo '{ "KPlugin": { "Authors": [{ "Name": "AURA" }], "Id": "Aura", "License": "MIT", "Name": "Aura" } }' > $paper/metadata.json
    runHook postInstall
  '';

  meta = {
    description = "Icon, theme and wallpaper of the AURA operating system";
    license = lib.licenses.mit;
    platforms = lib.platforms.all;
  };
}
