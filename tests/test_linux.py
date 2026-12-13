import os, tempfile, unittest, hashlib, io
from pathlib import Path
from unittest.mock import patch, MagicMock
from omniplay import Library, Console
from engines import detect, ENGINES, SYSTEMS
from downloads import fetch, PublicHTTPS


class Linux(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = Library(self.root / "data")

    def file(self, name, blob=b""):
        f = self.root / name
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_bytes(blob)
        return f

    def test_magic(self):
        for k, pos, code in [("gc", 28, "c2339f3d"), ("wii", 24, "5d1c9ea3")]:
            self.assertEqual(
                detect(self.file("a.iso", bytes(pos) + bytes.fromhex(code))), k
            )
        self.assertEqual(detect(self.file("a.iso", bytes(32768) + b"PSP_GAME")), "psp")
        self.assertEqual(detect(self.file("game/PS3_GAME/USRDIR/EBOOT.BIN")), "ps3")
        self.assertEqual(detect(self.file("PS2/Game.chd")), "ps2")
        self.assertIsNone(detect(self.file("Game.xci")))
        self.assertEqual(detect(self.file("Switch/Game.xci")), "switch")

    def test_adapters(self):
        for _, k, *_ in SYSTEMS.values():
            self.assertIn(k, ENGINES)
        self.assertNotIn("dolphin", ENGINES["dolphin"][1])

    def test_queue(self):
        self.file("README.md")
        self.file("ps1/a.cue", b'FILE "a.bin" BINARY')
        self.file("ps1/a.bin", b"data")
        p = self.file("b.chd")
        c = Console(self.lib)
        self.enterContext(patch("downloads.scan", return_value=""))
        for _ in range(2):
            self.lib.scan(self.root, "auto", c.ingest)
        self.assertEqual(len(self.lib.db["games"]), 1)
        self.assertEqual(len(self.lib.db["review"]), 1)
        self.lib.add(p, "ps2")
        self.assertFalse(self.lib.db["review"])
        self.assertEqual(self.lib.scan(self.root, "auto", c.ingest)["added"], 0)

    def test_missing_part(self):
        g = self.lib.add(self.file("ps1/t.cue", b'FILE "t.bin" BINARY'))[0]
        with self.assertRaisesRegex(ValueError, "Missing companion"):
            Console(self.lib).play(g["id"])

    def test_catalog(self):
        g = self.lib.add(self.file("disc.pkg"), "ps5")[0]
        with self.assertRaisesRegex(ValueError, "Catalog only"):
            Console(self.lib).play(g["id"])

    def test_reject(self):
        for url in (
            "http://example.org/a.gba",
            "https://example.org/a.exe",
            "https://127.0.0.1/a.gba",
        ):
            with self.assertRaises(ValueError):
                fetch(url, self.root, "", {})

    @patch("downloads.PublicHTTPS")
    def test_transfer(self, https):
        data = b"homebrew"
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.length = len(data)
        response.getheader.return_value = "application/octet-stream"
        url = "https://example.org/a.gba"
        response.read.side_effect = [data, b""]
        with self.assertRaises(ValueError):
            fetch(url, self.root, "0" * 64, {})
        self.assertFalse((self.root / "a.gba").exists())
        response.read.side_effect = [data, b""]
        self.assertEqual(
            fetch(url, self.root, hashlib.sha256(data).hexdigest(), {}).read_bytes(),
            data,
        )
        with self.assertRaises(ValueError):
            fetch(url, self.root, "", {})
