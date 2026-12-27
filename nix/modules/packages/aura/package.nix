# The `aura` command and the AURA Home app.
{
  lib,
  python3Packages,
  qt6,
  makeDesktopItem,
  copyDesktopItems,
  glib,
  xdg-utils,
}:

python3Packages.buildPythonApplication {
  pname = "aura-os";
  version = "1.0.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      (lib.fileset.fileFilter (file: !file.hasExt "pyc") ./aura_os)
      (lib.fileset.fileFilter (file: !file.hasExt "pyc") ./tests)
    ];
  };

  build-system = [ python3Packages.setuptools ];
  dependencies = with python3Packages; [
    anthropic
    pillow
    pyqt6
    pyqt6-webengine
  ];

  nativeBuildInputs = [
    copyDesktopItems
    qt6.wrapQtAppsHook
  ];
  buildInputs = [
    qt6.qtbase
    qt6.qtwayland
  ];

  # Wrap once, with Python's wrapper and Qt's settings together.
  dontWrapQtApps = true;
  preFixup = ''
    makeWrapperArgs+=("''${qtWrapperArgs[@]}" --prefix PATH : ${
      lib.makeBinPath [
        glib
        xdg-utils
      ]
    })
  '';

  checkPhase = ''
    runHook preCheck
    python -m unittest discover -s tests
    runHook postCheck
  '';

  desktopItems = [
    (makeDesktopItem {
      name = "aura-home";
      desktopName = "AURA Home";
      comment = "Your day, your assistant and this computer";
      exec = "aura-home";
      icon = "aura";
      categories = [ "Utility" ];
      startupWMClass = "aura-home";
    })
  ];

  meta = {
    description = "Personal home, assistant and system tool for AURA";
    license = lib.licenses.mit;
    mainProgram = "aura";
    platforms = lib.platforms.linux;
  };
}
