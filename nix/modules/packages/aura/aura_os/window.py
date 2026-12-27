"""The AURA Home window: a thin native frame around the local home page."""

from __future__ import annotations

import sys
import threading

from .server import Home


def main() -> None:
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QColor, QDesktopServices, QIcon
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication

    # `--first-run` is used at login: it only appears until you have set AURA up.
    server = Home()
    if "--first-run" in sys.argv and server.profile.data["setup_done"]:
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Page(QWebEnginePage):
        def acceptNavigationRequest(self, url, kind, main_frame):
            if url.host() == "127.0.0.1" and url.port() == server.server_port:
                return True
            QDesktopServices.openUrl(url)  # anything else belongs in the browser
            return False

    app = QApplication(sys.argv[:1])
    app.setApplicationName("AURA Home")
    app.setDesktopFileName("aura-home")
    app.setWindowIcon(QIcon.fromTheme("aura"))
    view = QWebEngineView()
    storage = QWebEngineProfile(view)  # unnamed, so it keeps nothing on disk
    page = Page(storage, view)
    page.setBackgroundColor(QColor("#0d1513" if server.profile.data["mode"] == "dark" else "#f3f7f5"))
    page.titleChanged.connect(view.setWindowTitle)
    view.setPage(page)
    view.resize(1120, 760)
    view.load(QUrl(server.url))
    view.show()
    code = app.exec()
    # The page must go before its profile, or Qt complains on exit.
    view.setPage(None)
    page.deleteLater()
    sys.exit(code)


if __name__ == "__main__":
    main()
