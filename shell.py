"""One Qt application owns the local renderer and server lifetime."""

import os, sys, threading, signal, subprocess, json, time
import managed
from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QImage, QPainter, QFont, QColor
from PyQt6.QtCore import QEvent, QRectF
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
        if self.console.surface:
            if not self.console.surface.paused and not self.console.surface.closing:
                self.console.session("pause")
            event.ignore()
        elif self.console.hosted and self.console.host_helper:
            if self.console.host_helper.poll() is None:
                self.console.host_helper.send_signal(signal.SIGUSR1)
            event.ignore()
        elif self.console.blocked():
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
    if (
        os.getenv("DISPLAY")
        and managed.preferences(console.lib.db.get("playback"))["embedded"]
    ):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb;wayland")
    elif os.getenv("WAYLAND_DISPLAY"):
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
    console.native_ui = True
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
    player = Player(view)
    view.load(QUrl(url))
    previously_active = False
    current_mode = console.window_mode

    def update_displays():
        if app.platformName() == "xcb":
            console.host_id = int(view.winId())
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


class GamePads:
    """Poll standard SDL mappings even if Qt WebEngine lacks Gamepad API."""

    def __init__(self):
        import ctypes as c

        s = self.sdl = c.CDLL("libSDL2-2.0.so.0")
        for name, result, args in (
            ("InitSubSystem", c.c_int, [c.c_uint]),
            ("NumJoysticks", c.c_int, []),
            ("GameControllerOpen", c.c_void_p, [c.c_int]),
            ("GameControllerGetAttached", c.c_int, [c.c_void_p]),
            ("GameControllerClose", None, [c.c_void_p]),
            ("GameControllerGetButton", c.c_ubyte, [c.c_void_p, c.c_int]),
            ("GameControllerGetAxis", c.c_short, [c.c_void_p, c.c_int]),
            ("GameControllerUpdate", None, []),
            ("GameControllerEventState", c.c_int, [c.c_int]),
            ("PumpEvents", None, []),
        ):
            f = getattr(s, "SDL_" + name)
            f.restype, f.argtypes = result, args
        if s.SDL_InitSubSystem(0x2000):
            raise OSError("SDL controllers unavailable")
        s.SDL_GameControllerEventState(0)
        self.handles = []
        self.count = -1
        self.next = 0

    def poll(self):
        s = self.sdl
        if time.monotonic() >= self.next:
            s.SDL_PumpEvents()
            self.next = time.monotonic() + 1
            count = s.SDL_NumJoysticks()
            if count != self.count or any(
                not s.SDL_GameControllerGetAttached(h) for h in self.handles
            ):
                for h in self.handles:
                    s.SDL_GameControllerClose(h)
                self.count = count
                self.handles = []
                for i in range(count):
                    h = s.SDL_GameControllerOpen(i)
                    if h:
                        self.handles.append(h)
                    if len(self.handles) == 4:
                        break
        s.SDL_GameControllerUpdate()
        for h in self.handles:
            # Standard browser order. Single shared source for menus and gameplay.
            btn = [
                s.SDL_GameControllerGetButton(h, i) if i >= 0 else 0
                for i in (0, 1, 2, 3, 9, 10, -1, -1, 4, 6, 7, 8, 11, 12, 13, 14, 5)
            ]
            axes = [s.SDL_GameControllerGetAxis(h, i) for i in range(6)]
            btn[6], btn[7] = int(axes[4] > 16000), int(axes[5] > 16000)
            yield btn, axes[:4]


class Player(QWidget):
    """Opaque native surface. Only one still image crosses to the web UI on pause."""

    def __init__(self, view):
        super().__init__(view)
        self.hide()
        self.view = view
        self.console = view.console
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.frame = QImage()
        self.current = None
        self.aspect = 1
        self.fps = 0
        self.pressed = set()
        self.touch = None
        self.chord = False
        self.last_pads = None
        self.sdl = None
        try:
            self.sdl = GamePads()
        except (OSError, AttributeError):
            pass
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(24)
        self.overlay = False
        self.view.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(self.view.rect())
        return False

    def event(self, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Tab:
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F1, Qt.Key.Key_Pause):
            if not event.isAutoRepeat():
                self.pause()
            return
        if event.key() == Qt.Key.Key_F11:
            if not event.isAutoRepeat():
                self.view.page().runJavaScript("fullscreen()")
            return
        self.pressed.add(
            event.key() if event.key() != Qt.Key.Key_Enter else Qt.Key.Key_Return
        )

    def keyReleaseEvent(self, event):
        if not event.isAutoRepeat():
            self.pressed.discard(
                event.key() if event.key() != Qt.Key.Key_Enter else Qt.Key.Key_Return
            )

    def focusOutEvent(self, event):
        self.pressed.clear()
        self.touch = None
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton or (
            event.position().y() < 42 and event.position().x() > self.width() - 52
        ):
            self.pause()
        else:
            self.touch = event.position()

    def mouseMoveEvent(self, event):
        if self.touch is not None:
            self.touch = event.position()

    def mouseReleaseEvent(self, event):
        self.touch = None

    def pause(self):
        c = self.console
        with c.lock:
            if (
                self.current
                and self.current is c.surface
                and not self.current.closing
                and not self.current.paused
            ):
                c.session("pause")

    def snapshot(self):
        self.pressed.clear()
        self.touch = None
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        self.grab().save(buf, "JPG", 87)
        data = bytes(buf.data().toBase64()).decode("ascii")
        self.view.page().runJavaScript(
            "window.showPause?.("
            + json.dumps(self.console.active)
            + ",'data:image/jpeg;base64,"
            + data
            + "')"
        )
        self.hide()
        self.view.setFocus()
        self.overlay = True

    def tick(self):
        c = self.console
        if c.hosted:
            self.timer.setInterval(120)
            return
        current = c.surface
        pads = list(self.sdl.poll()) if self.sdl else []
        if not current or current.paused or current.closing:
            interval = 24 if pads or current else 120
            if self.timer.interval() != interval:
                self.timer.setInterval(interval)
            if current and current.paused and not self.overlay:
                self.current = current
                self.snapshot()
            if not current or current.closing:
                if self.current is not None:
                    self.hide()
                    self.frame = QImage()
                    self.raw = None
                self.current = None
                self.overlay = False
            menu_pads = [
                (btn, [round(a / 32768, 1) for a in axes]) for btn, axes in pads
            ]
            if menu_pads != self.last_pads:
                self.last_pads = menu_pads
                self.view.page().runJavaScript(
                    "window.nativePads=" + json.dumps(menu_pads)
                )
            return
        now = time.monotonic()
        words = current.words
        if self.current is not current or self.overlay:
            self.overlay = False
            self.current = current
            self.pressed.clear()
            self.touch = None
            self.last_pads = None
            self.sequence = 0
            self.last_time = now
            self.last_count = words[5]
            self.fps = 0
            self.timer.setInterval(5)
            self.setGeometry(self.view.rect())
            self.show()
            self.raise_()
            self.setFocus()
        if now - self.last_time >= 1:
            self.fps = (words[5] - self.last_count) / (now - self.last_time)
            self.last_time, self.last_count = now, words[5]
        if QApplication.applicationState() in (
            Qt.ApplicationState.ApplicationInactive,
            Qt.ApplicationState.ApplicationHidden,
        ):
            self.pause()
            return
        pref = c.lib.db.get("playback", managed.DEFAULTS)
        self.inputs(words, pref, pads)
        seq = words[0]
        if seq == self.sequence or seq & 1:
            return
        w, h, fmt = words[1:4]
        size = w * h * (4 if fmt == 1 else 2)
        if not (0 < w <= 4096 and 0 < h <= 4096 and size <= 16777216 and fmt < 3):
            return
        data = current.memory[4096 : 4096 + size]
        if words[0] != seq:
            return
        self.sequence = seq
        self.aspect = words[6] / 10000 or w / h
        self.raw = data
        self.frame = QImage(
            data,
            w,
            h,
            size // h,
            (
                QImage.Format.Format_RGB555,
                QImage.Format.Format_RGB32,
                QImage.Format.Format_RGB16,
            )[fmt],
        )
        self.update()

    def inputs(self, words, pref, pads):
        mappings = pref["keys"]
        if mappings is not getattr(self, "mappings", None):
            self.mappings = mappings
            self.bindings = [keycode(mappings[name]) for name in managed.CONTROLS]
        down = [key in self.pressed for key in self.bindings]
        chord = any((b[8] and b[9]) or b[16] for b, _ in pads)
        if chord and not self.chord:
            self.pause()
        self.chord = chord
        for port in range(4):
            mask = sum(int(v) << i for i, v in enumerate(down[:16])) if not port else 0
            axes = [0] * 4
            if port < len(pads):
                b, axes = pads[port]
                mask |= sum(
                    int(b[n]) << i
                    for i, n in enumerate(
                        (0, 2, 8, 9, 12, 13, 14, 15, 1, 3, 4, 5, 6, 7, 10, 11)
                    )
                )
                for i, v in enumerate((-axes[1], axes[1], -axes[0], axes[0])):
                    if v > 16000:
                        mask |= 1 << (4 + i)
            if not port:
                if down[18] or down[19]:
                    axes[2] = (down[19] - down[18]) * 32767
                if down[16] or down[17]:
                    axes[3] = (down[17] - down[16]) * 32767
            words[16 + port] = mask
            for i, v in enumerate(axes):
                words[20 + port * 4 + i] = v & 65535
        words[38] = 0
        if self.touch is not None and not self.frame.isNull():
            for dest, src in self.regions():
                if dest.contains(self.touch):
                    for i, (delta, length, start, span, total) in enumerate(
                        (
                            (
                                self.touch.x() - dest.x(),
                                dest.width(),
                                src.x(),
                                src.width(),
                                self.frame.width(),
                            ),
                            (
                                self.touch.y() - dest.y(),
                                dest.height(),
                                src.y(),
                                src.height(),
                                self.frame.height(),
                            ),
                        )
                    ):
                        words[36 + i] = (
                            round(
                                ((start + span * delta / length) / total * 2 - 1)
                                * 32767
                            )
                            & 65535
                        )
                    words[38] = 1

    def regions(self):
        w, h = self.width(), self.height()
        fw, fh = self.frame.width(), self.frame.height()
        prefs = self.console.lib.db.get("play_settings", {})
        if (
            self.current
            and self.current.env["OMNIS_CORE"].endswith("desmume_libretro.so")
            and fh == fw * 1.5
        ):
            layout = prefs.get("layout", "auto")
            if layout == "auto":
                layout = "top" if w > h * 1.25 else "stacked"
            if layout != "stacked":
                ratio = prefs.get("ratio", 1.75) if layout != "equal" else 1
                ratio = float(ratio)
                small = min(w / (1 + ratio), h * 4 / 3 / ratio)
                a, b = (
                    (small, small * ratio)
                    if layout == "bottom"
                    else (small * ratio, small)
                )
                x = (w - a - b) / 2
                return [
                    (
                        QRectF(x + offset, (h - width * 0.75) / 2, width, width * 0.75),
                        QRectF(0, i * fh / 2, fw, fh / 2),
                    )
                    for i, (offset, width) in enumerate(((0, a), (a, b)))
                ]
        aspect = self.aspect
        scale = min(w / (fh * aspect), h / fh)
        if self.console.lib.db.get("profile") == "pixel" and scale > 1:
            scale = int(scale)
        a, b = fh * aspect * scale, fh * scale
        return [(QRectF((w - a) / 2, (h - b) / 2, a, b), QRectF(0, 0, fw, fh))]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if not self.frame.isNull():
            painter.setRenderHint(
                QPainter.RenderHint.SmoothPixmapTransform,
                self.console.lib.db.get("profile") == "soft",
            )
            for dest, src in self.regions():
                painter.drawImage(dest, self.frame, src)
        pref = self.console.lib.db.get("playback", managed.DEFAULTS)
        corner = pref["hud"]
        if corner != "off" and self.fps > 0:
            text = f"{self.fps:.1f} FPS"
            if pref["stats"] == "full":
                text += f"    {1000/self.fps:.1f} ms"
            painter.setFont(QFont("monospace", 11, QFont.Weight.DemiBold))
            width = painter.fontMetrics().horizontalAdvance(text) + 24
            rect = QRectF(
                14 if corner[1] == "l" else self.width() - width - 14,
                14 if corner[0] == "t" else self.height() - 46,
                width,
                32,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(7, 11, 21, 195))
            painter.drawRoundedRect(rect, 8, 8)
            painter.setPen(QColor("#f4fcff"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


def keycode(key):
    if len(key) == 1:
        return ord(key)
    name = {"ENTER": "Return", "CTRL": "Control", "BACKSPACE": "Backspace"}.get(
        key, key.title()
    )
    return int(getattr(Qt.Key, "Key_" + name))
