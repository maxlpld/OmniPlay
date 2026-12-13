"""One Qt application owns the local renderer and server lifetime."""

import os, sys, threading, signal, subprocess
from PyQt6.QtCore import QBuffer, QIODevice, QTimer, QUrl, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox, QStyle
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


def desktop_icon(app):
    if "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
        try:
            theme = (
                subprocess.check_output(
                    ["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"],
                    text=True,
                    timeout=1,
                    stderr=subprocess.DEVNULL,
                )
                .strip()
                .strip("'")
            )
            if theme:
                QIcon.setThemeName(theme)
        except (OSError, subprocess.SubprocessError):
            pass
    return QIcon.fromTheme(
        "applications-games",
        app.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
    )


def run(server, console, url, fullscreen):
    if os.getenv("WAYLAND_DISPLAY"):
        # A native Wayland Qt session exposes physical connector names.
        os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    app = QApplication(["OMNIS"])
    app.setApplicationName("OMNIS")
    app.setDesktopFileName("omniplay")
    icon = desktop_icon(app)
    app.setWindowIcon(icon)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if icon.pixmap(64, 64).save(buffer, "PNG"):
        console.app_icon = bytes(buffer.data())
    view = Window()
    view.console = console
    page = Page(view)
    page.port = server.server_port
    view.setPage(page)
    view.setWindowTitle("OMNIS")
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
    current_mode = console.window_mode

    def update_displays():
        screens = []
        for screen in app.screens():
            rect = screen.geometry()
            if rect.width() and rect.height():
                screens.append(
                    {
                        "name": screen.name(),
                        "label": screen.model() or screen.name(),
                        "rect": (rect.x(), rect.y(), rect.width(), rect.height()),
                        "primary": screen == app.primaryScreen(),
                    }
                )
        console.displays = screens

    update_displays()

    def tick():
        nonlocal previously_active, current_mode
        if not thread.is_alive() or console.updates.restart or console.uninstall_mode:
            app.quit()
            return
        if current_mode != console.window_mode:
            current_mode = console.window_mode
            if current_mode == "console":
                view.showFullScreen()
            else:
                view.showNormal()
        update_displays()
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
                if current_mode == "console":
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
    if console.uninstall_mode:
        from devices import uninstall
        from pathlib import Path

        try:
            uninstall(
                Path(__file__).resolve().parent,
                console.uninstall_mode,
                check_lock=False,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(None, "OMNIS uninstall", str(error))
    if console.updates.restart:
        os.execv(sys.executable, [sys.executable, *sys.argv])
