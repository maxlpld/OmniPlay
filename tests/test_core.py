import json, tempfile, time, unittest, os, threading, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from engines import detect, candidates, launch_command
from omniplay import Library, Console, handler


class Core(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.lib = Library(self.root / "data")
        self.console = Console(self.lib)
        self.enterContext(patch("downloads.scan", return_value=""))
        self.enterContext(patch.object(self.console, "ask", return_value="keep"))
        self.rom = self.root / "Game with spaces.gba"
        self.rom.write_bytes(b"placeholder")

    def tearDown(self):
        self.console.stop()
        self.tmp.cleanup()

    def test_detect(self):
        self.assertEqual(detect("test.GBA"), "gba")
        self.assertEqual(detect("a.nds"), "nds")
        self.assertIsNone(detect("a.iso"))
        self.assertIn("ps2", candidates("a.iso"))

    def test_import_persistence(self):
        g, new = self.lib.add(self.rom)
        self.assertTrue(new)
        self.assertFalse(self.lib.add(self.rom)[1])
        self.assertEqual(
            Library(self.lib.path).game(g["id"])["name"], "Game with spaces"
        )

    def test_manual_selection(self):
        p = self.root / "disc.iso"
        p.touch()
        with self.assertRaises(ValueError):
            self.lib.add(p)
        self.assertEqual(self.lib.add(p, "ps2")[0]["system"], "ps2")
        with self.assertRaises(ValueError):
            self.lib.add(p, "gba")

    def test_existing_copy_preserves_resume_and_can_lose_original(self):
        import managed

        game, _ = self.lib.add(self.rom)
        game["favorite"] = True
        states = managed.folder(self.lib.path, game) / "states"
        states.mkdir(parents=True)
        (states / (self.rom.stem + ".state.auto")).write_bytes(b"saved")
        self.console.ingest(self.rom, store=game)
        self.assertFalse(self.lib.add(self.rom)[1])
        self.assertEqual(
            self.lib.scan(self.root, "auto", self.console.ingest)["added"], 0
        )
        self.rom.unlink()
        reopened = Library(self.lib.path).game(game["id"])
        self.assertEqual(Path(reopened["path"]).read_bytes(), b"placeholder")
        self.assertTrue(reopened["favorite"])
        self.assertTrue(managed.checkpoint(self.lib.path, reopened))

    def test_failed_copy_retains_link(self):
        game, _ = self.lib.add(self.rom)
        with patch.object(self.lib, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.console.ingest(self.rom, store=game)
        self.assertEqual(game["path"], str(self.rom))
        self.assertNotIn("source", game)
        self.assertFalse(self.console.job.get("running"))
        self.assertFalse(list((self.lib.path / "games").rglob("*.gba")))

    def test_multipart_stays_linked(self):
        disc = self.root / "Game.wbfs"
        disc.write_bytes(b"first")
        disc.with_suffix(".wbf1").write_bytes(b"second")
        game, _ = self.lib.add(disc)
        with self.assertRaises(ValueError):
            self.console.ingest(disc, store=game)

    def test_wii_nkit_legacy_title_and_cover(self):
        from downloads import cover_urls

        image = self.root / "Wii Sports (USA) (Rev 1).nkit.iso"
        image.write_bytes(b"RSPE01" + bytes(18) + bytes.fromhex("5d1c9ea3"))
        game, _ = self.lib.add(image)
        game["name"] = image.stem
        self.lib.save()
        game = Library(self.lib.path).game(game["id"])
        self.assertEqual(game["system"], "wii")
        self.assertEqual(game["name"], "Wii Sports (USA) (Rev 1)")
        urls = list(cover_urls(game))
        self.assertTrue(urls[0].endswith("/US/RSPE01.png"))
        self.assertTrue(urls[-1].endswith("/Wii%20Sports%20%28USA%29.png"))

    def test_scan(self):
        (self.root / "disc.iso").touch()
        (self.root / "foo.nds").write_bytes(b"ds")
        (self.root / "unrelated.txt").touch()
        r = self.lib.scan(self.root, "auto", self.console.ingest)
        self.assertEqual(r["added"], 2)
        self.assertEqual(len(r["ambiguous"]), 1)

    def test_launch_args(self):
        with patch("engines.shutil.which", return_value=None):
            cmd, mode = launch_command("mgba", self.rom, {}, {"io.mgba.mGBA"})
        self.assertEqual(mode, "flatpak")
        self.assertEqual(cmd[-1], str(self.rom))
        self.assertIn(f"--filesystem={self.rom}:ro", cmd)
        self.assertNotIn(f"--filesystem={self.root}:ro", cmd)
        self.assertIn("--unshare=network", cmd)
        self.assertIn("--nofilesystem=host:reset", cmd)

    @unittest.skipUnless(Path("/usr/bin/bwrap").exists(), "needs bubblewrap")
    def test_launch_switch(self):
        p = self.root / "dummy"
        p.write_text("#!/bin/sh\nsleep 30\n")
        p.chmod(0o755)
        self.lib.db["overrides"]["mgba"] = str(p)
        a = self.lib.add(self.rom)[0]
        bpath = self.root / "second.gba"
        bpath.touch()
        b = self.lib.add(bpath)[0]
        self.console.play(a["id"])
        self.assertEqual(self.console.state()["active"], a["id"])
        with self.assertRaises(ValueError):
            self.console.play(b["id"])
        self.console.stop()
        self.assertIsNone(self.console.state()["active"])
        self.console.play(b["id"])
        self.assertEqual(self.console.state()["active"], b["id"])

    @unittest.skipUnless(Path("/usr/bin/bwrap").exists(), "needs bubblewrap")
    def test_normal_exit(self):
        p = self.root / "dummy"
        p.write_text("#!/bin/sh\nexit 0\n")
        p.chmod(0o755)
        self.lib.db["overrides"]["mgba"] = str(p)
        a = self.lib.add(self.rom)[0]
        self.console.play(a["id"])
        self.console.proc.wait(timeout=2)
        self.assertIsNone(self.console.state()["active"])
        self.assertEqual(self.console.last_exit["code"], 0)

    def test_http_auth_and_import(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.console, "secret"))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        url = f"http://127.0.0.1:{srv.server_port}"

        def req(path, body=None, token="secret", origin=None):
            headers = {"X-Omni-Token": token, "Content-Type": "application/json"}
            if origin:
                headers["Origin"] = origin
            return urllib.request.urlopen(
                urllib.request.Request(
                    url + path,
                    data=None if body is None else json.dumps(body).encode(),
                    headers=headers,
                ),
                timeout=4,
            )

        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                req("/api/state", token="wrong")
            self.assertEqual(e.exception.code, 403)
            with self.assertRaises(urllib.error.HTTPError) as e:
                req(
                    "/api/import",
                    {"path": str(self.rom)},
                    origin="https://evil.example",
                )
            self.assertEqual(e.exception.code, 403)
            with req("/api/import", {"path": str(self.rom)}) as r:
                self.assertEqual(json.load(r)["id"], self.console.job["id"])
            for _ in range(100):
                if not self.console.job["running"]:
                    break
                time.sleep(0.02)
            g = self.lib.game(self.console.job["game"])
            with req("/api/favorite", {"id": g["id"]}) as r:
                self.assertEqual(r.status, 200)
            with req("/api/state") as r:
                self.assertTrue(json.load(r)["games"][0]["favorite"])
            with req("/api/remove", {"id": g["id"]}) as r:
                self.assertEqual(r.status, 200)
            self.assertTrue(self.rom.exists())
        finally:
            srv.shutdown()
            srv.server_close()
            t.join()


if __name__ == "__main__":
    unittest.main()
