"""Exercise the native player, keyboard, frozen menu and clean save in a temporary library."""

import os, sys, tempfile, shutil
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtTest import QTest
import shell, managed
from omniplay import Library, Console, handler, ROOT, ThreadingHTTPServer

tmp = tempfile.TemporaryDirectory()
root = Path(tmp.name)
os.environ.update(HOME=tmp.name, XDG_CONFIG_HOME=tmp.name)
c = Console(Library(root / "lib"))
rom = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "extras/Beacon.gba")
g = c.lib.add(shutil.copy(rom, root))[0]
c.lib.db["playback"] = managed.preferences({"hud": "tl", "stats": "full"})
c.lib.save()
server = ThreadingHTTPServer(("127.0.0.1", 0), handler(c, "tok"))
result = []


class Check(shell.Window):
    def load(self, url):
        self.loadFinished.connect(lambda ok: QTimer.singleShot(900, self.launch))
        QTimer.singleShot(12500, self.finish)
        super().load(url)

    def launch(self):
        self.page().runJavaScript('document.querySelector("[data-play]").click()')
        QTimer.singleShot(3100, self.pauseGame)

    def pauseGame(self):
        self.player = self.findChild(shell.Player)
        print("Game FPS", self.player.fps, flush=True)
        result.append(
            self.player.isVisible() and self.player.hasFocus() and self.player.fps > 0
        )
        if not c.surface:
            self.finish()
            return
        QTest.keyPress(self.player, Qt.Key.Key_X)
        QTimer.singleShot(100, self.release)

    def release(self):
        result.append(c.surface.words[16])
        QTest.keyRelease(self.player, Qt.Key.Key_X)
        QTest.keyClick(self.player, Qt.Key.Key_Escape)
        QTimer.singleShot(550, self.menu)

    def menu(self):
        self.count = c.surface.words[5]
        self.page().runJavaScript(
            'document.querySelector("[data-quick=playback]").click()'
        )
        QTimer.singleShot(450, self.resume)

    def resume(self):
        result.append(c.surface.paused and c.surface.words[5] == self.count)
        self.page().runJavaScript(
            'document.querySelector("#opt-hud").value="br";document.querySelector("#opt-hud").dispatchEvent(new Event("change",{bubbles:true}));'
        )
        QTimer.singleShot(
            250,
            lambda: self.page().runJavaScript(
                'back();document.querySelector("[data-session=resume]").click()'
            ),
        )
        QTimer.singleShot(1450, self.leave)

    def leave(self):
        result.append(
            c.surface.words[5] > self.count and c.lib.db["playback"]["hud"] == "br"
        )
        QTest.keyClick(self.player, Qt.Key.Key_Escape)
        QTimer.singleShot(
            300,
            lambda: self.page().runJavaScript(
                'document.querySelector("[data-quick=exit]").click()'
            ),
        )
        QTimer.singleShot(
            600,
            lambda: self.page().runJavaScript(
                'document.querySelector("[data-session=exit]").click()'
            ),
        )
        QTimer.singleShot(2000, self.finish)

    def finish(self):
        c.reap()
        print("Player checks", result, c.last_exit, flush=True)
        if c.active:
            c.stop()
        self.close()


with patch.object(shell, "Window", Check):
    shell.run(server, c, f"http://127.0.0.1:{server.server_port}/#tok", False)
assert (
    result == [True, 256, True, True]
    and c.last_exit["saved"]
    and c.last_exit["code"] == 0
), c.log("game")
