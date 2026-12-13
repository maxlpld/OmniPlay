"""Smoke-test the installed UI surface with no external browser."""

import sys, tempfile, os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shell
from omniplay import Console, Library, handler, ThreadingHTTPServer
from PyQt6.QtCore import QTimer
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    os.environ["HOME"] = tmp
    c = Console(Library(Path(tmp) / "lib"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(c, "test"))
    result = []

    class Check(shell.Window):
        def load(self, url):
            def check():
                self.page().runJavaScript(
                    """(()=>{if(!document.querySelector('[data-beacon]'))return 'missing';go('settings');document.querySelector('[data-section=updates]').click();if(!document.querySelector('[data-check]'))return 'no update';go('import');setTimeout(()=>document.querySelector('[data-pick=file]').click(),30);return 'loaded'})()""",
                    result.append,
                )
                QTimer.singleShot(900, finish)

            def finish():
                self.page().runJavaScript(
                    "document.querySelector('dialog h2')?.textContent", result.append
                )
                QTimer.singleShot(350, self.close)

            self.loadFinished.connect(lambda ok: QTimer.singleShot(1000, check))
            QTimer.singleShot(9500, self.close)
            super().load(url)

    with patch.object(shell, "Window", Check):
        shell.run(server, c, f"http://127.0.0.1:{server.server_port}/#test", True)
    assert result == ["loaded", "Choose file"], result
    print("PASS Qt fullscreen, updates, embedded picker, clean shutdown")
