"""One Qt application owns the local renderer and server lifetime."""

import os, sys, threading, signal
from PyQt6.QtCore import QTimer, QUrl, Qt
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return (
            url.scheme() == "http"
            and url.host() == "127.0.0.1"
            and url.port() == self.port
            and url.path() == "/"
        )

    def createWindow(self, *args):
        return None


class Window(QWebEngineView):
    def closeEvent(self, event):
        if self.console.blocked():
            self.page().runJavaScript(
                "toast('Close the running game or wait for setup to finish.')"
            )
            event.ignore()
        else:
            super().closeEvent(event)


def run(server, console, url, fullscreen):
    app = QApplication(["OmniPlay"])
    app.setApplicationName("OmniPlay")
    view = Window()
    view.console = console
    page = Page(view)
    page.port = server.server_port
    view.setPage(page)
    view.setWindowTitle("OmniPlay")
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    view.settings().setAttribute(
        QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
    )
    view.settings().setAttribute(
        QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True
    )

    def toggle(req):
        req.accept()
        if req.toggleOn():
            view.showFullScreen()
        else:
            view.showNormal()

    page.fullScreenRequested.connect(toggle)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    view.resize(1280, 800)
    view.showFullScreen() if fullscreen else view.show()
    view.load(QUrl(url))
    previously_active = False

    def tick():
        nonlocal previously_active
        if not thread.is_alive() or console.updates.restart:
            app.quit()
            return
        if console.screen:
            screens = app.screens()
            target = (
                screens[(screens.index(view.screen()) + 1) % len(screens)]
                if view.screen() in screens
                else screens[0]
            )
            if len(screens) > 1:
                view.showNormal()
                view.windowHandle().setScreen(target)
                view.move(target.geometry().topLeft())
                view.showFullScreen()
            else:
                page.runJavaScript("toast('Only one display is active.')")
            console.screen = False
        if previously_active and not console.active:
            view.raise_()
            view.activateWindow()
            view.setFocus()
        previously_active = bool(console.active)

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(250)
    signal.signal(signal.SIGINT, lambda *_: view.close())
    app.exec()
    server.shutdown()
    server.server_close()
    if console.updates.restart:
        os.execv(sys.executable, [sys.executable, *sys.argv])
