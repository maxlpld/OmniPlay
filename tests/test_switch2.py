"""Synthetic container tests. No game code, commercial content or keys."""
import hashlib
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import engines
from omniplay import Console, Library
import provision


def sample():
    data = bytearray(512)
    struct.pack_into("<4sHHQQ", data, 0, b"NUP\x01", 128, 1, 128, 256)
    struct.pack_into("<QQII", data, 56, 384, len(data), 1, 0)
    struct.pack_into("<4sI", data, 128, b"TOC\x01", 1)
    return data


class Switch2(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.enterContext(patch("pathlib.Path.home", return_value=self.root))
        self.game = self.root / "Test game.NUP"
        self.game.write_bytes(sample())
        self.console = Console(Library(self.root / "library"))
        self.scan = self.enterContext(patch("downloads.scan", return_value=""))

    def test_import_and_play(self):
        self.assertEqual(engines.candidates(self.game), ["switch2"])
        g, added = self.console.ingest(self.game, quarantine=self.root)
        self.assertTrue(added)
        self.assertEqual(g["system"], "switch2")
        self.assertTrue(self.scan.called)
        self.scan.reset_mock()
        image = self.root / "engine"
        with patch("omniplay.ensure_switch2", return_value=image) as install, patch.object(
            self.console, "_launch"
        ) as launch:
            self.console.play(g["id"])
            self.assertTrue(self.scan.called)
            install.assert_called_once()
            self.assertEqual(launch.call_args.kwargs["switch2_image"], image)
        cmd, mode = engines.launch_command("switch2", g["path"], {}, set(), switch2_image=image)
        self.assertEqual(mode, "native")
        self.assertEqual(cmd, [str(image), "--appimage-extract-and-run", "-f", "-g", g["path"]])

    def test_reject_invalid(self):
        for data in (b"incorrect", sample()[:-1], bytes(512)):
            self.game.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                self.console.ingest(self.game, quarantine=self.root)
        self.assertFalse(self.console.lib.db["games"])
        with self.assertRaisesRegex(ValueError, "requires"):
            engines.launch_command("switch2", "old.xci", {}, set())
        self.assertEqual(engines.SYSTEMS["switch"][1], "switch")

    def test_approval_and_cache(self):
        def response(data):
            stream = io.BytesIO(data)
            stream.geturl = lambda: provision.EGLANTINE_URL
            return stream
        with patch("provision.EGLANTINE_SHA", hashlib.sha256(b"approved").hexdigest()), patch(
            "urllib.request.urlopen", side_effect=[response(b"bad"), response(b"approved"), response(b"approved")]
        ) as download, patch("downloads._clam", return_value="flagged") as scanner, patch(
            "os.confstr", return_value="glibc 2.40"
        ):
            with self.assertRaisesRegex(ValueError, "checksum"):
                provision.ensure_switch2(self.root, {})
            with self.assertRaisesRegex(ValueError, "blocked"):
                provision.ensure_switch2(self.root, {})
            self.assertFalse(provision.switch2_path(self.root).exists())
            scanner.return_value = ""
            image = provision.ensure_switch2(self.root, {})
            self.assertEqual(image.read_bytes(), b"approved")
            self.assertEqual(provision.ensure_switch2(self.root, {}), image)
            self.assertEqual(download.call_count, 3)
            self.assertEqual(scanner.call_count, 3)
