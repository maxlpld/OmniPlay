"""Defensive checks use temporary files, dummy signatures and no external network."""

import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import devices
import downloads
from omniplay import Console, Library, Skipped


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch("pathlib.Path.home", return_value=self.root))
        self.c = Console(Library(self.root / "library"))
        self.p = self.root / "Example.gba"
        self.p.write_bytes(b"fixture")

    def await_job(self, prompt=False):
        for i in range(500):
            job = self.c.job.copy()
            if not job["running"] or job.get("prompt") and prompt:
                return job
            time.sleep(0.01)
        self.fail(self.c.job)

    def test_decisions_are_single_use_and_file_bound(self):
        with patch("downloads.scan", return_value="test alert"):
            self.c.start_import("import", dict(path=str(self.p)))
            q = self.await_job(True)["prompt"]
            self.assertEqual(q["actions"], ["skip", "override", "delete"])
            self.assertFalse(self.c.lib.db["games"])
            with self.assertRaises(ValueError):
                self.c.decide(dict(token=q["token"], action="erase"))
            self.c.decide(dict(token=q["token"], action="delete"))
            confirmation = self.await_job(True)["prompt"]
            self.assertTrue(self.p.exists())
            with self.assertRaises(ValueError):
                self.c.decide(dict(token=q["token"], action="delete"))
            self.p.unlink()
            self.p.write_bytes(b"replacement")
            self.c.decide(dict(token=confirmation["token"], action="erase"))
            self.assertIn("changed", self.await_job()["message"])
            self.assertEqual(self.p.read_bytes(), b"replacement")
            self.assertFalse(self.c.lib.db["games"])

    def test_detected_file_erase_or_skip(self):
        for answers in (["skip"], ["delete", "keep"], ["delete", "erase"]):
            with patch("downloads.scan", return_value="test detection"), patch.object(
                self.c, "ask", side_effect=answers
            ), self.assertRaises(Skipped):
                self.c.ingest(self.p)
            self.assertEqual(self.p.exists(), answers[-1] != "erase")
            self.assertFalse(self.c.lib.db["games"])
            self.assertFalse(list((self.c.lib.path / "games").iterdir()))

    def test_corrupt_copy_cannot_delete_source(self):
        def respond(kind, source, message, actions):
            if kind == "stored":
                g = Library(self.c.lib.path).db["games"][0]
                Path(g["path"]).write_bytes(b"changed")
                return "delete"
            return "erase"

        with patch("downloads.scan", return_value=""), patch.object(
            self.c, "ask", side_effect=respond
        ), self.assertRaisesRegex(ValueError, "Original kept"):
            self.c.ingest(self.p)
        self.assertTrue(self.p.exists())

    def test_no_signatures_is_not_a_pass(self):
        with patch.object(downloads, "DATABASE", self.root / "absent"), patch.object(
            self.c, "ask", return_value="skip"
        ) as prompt, self.assertRaises(Skipped):
            self.c.ingest(self.p)
        self.assertIn("missing", prompt.call_args.args[2])

    def test_scan_checks_each_track_and_stops_before_new_data(self):
        cue = self.root / "demo.cue"
        cue.write_text('FILE "song.bin" BINARY')
        part = self.root / "song.bin"
        part.write_bytes(b"part")
        with patch("downloads.scan", return_value="") as scan, patch.object(
            self.c, "ask"
        ) as ask:
            game, _ = self.c.ingest(cue, "ps1")
            self.assertEqual([x.args[0] for x in scan.call_args_list], [cue, part])
            ask.assert_not_called()
        part.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.c.play(game["id"])
        cue.write_text('FILE "../escape.bin" BINARY')
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            self.c.play(game["id"])

    def test_inbox_and_download_use_same_gate(self):
        inbox = self.c.inbox / "test.gba"
        inbox.write_bytes(b"test")
        with patch("downloads.fetch", return_value=inbox), patch(
            "downloads.scan", return_value="test alert"
        ) as scan, patch.object(self.c, "ask", return_value="skip"):
            for kind in ("startup", "inbox", "scan", "download"):
                self.c.start_import(
                    kind, dict(path=self.c.inbox, url="https://example.org/test.gba")
                )
                self.await_job()
                self.assertFalse(self.c.lib.db["games"])
            self.assertEqual(scan.call_count, 4)


class SandboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not Path("/usr/bin/bwrap").exists():
            raise unittest.SkipTest("requires Linux Bubblewrap")
        with devices.sandbox() as (args, fd):
            check = subprocess.run(
                args + ["--", "/usr/bin/true"], pass_fds=(fd,), capture_output=True
            )
            if check.returncode and b"permitted" in check.stderr:
                raise unittest.SkipTest("user namespaces unavailable")
            check.check_returncode()

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.enterContext(patch("pathlib.Path.home", return_value=self.root))
        self.c = Console(Library(self.root / "library"))
        self.arc = self.root / "sample.zip"

    def test_workers_and_player_cannot_access_sibling_or_internet(self):
        sentinel = self.root / "private"
        sentinel.write_text("hidden")
        rom = self.root / "game.gba"
        rom.write_bytes(b"game")
        script = """
import os,socket,sys
assert not os.path.exists(sys.argv[1])
assert "OMNIS_SECRET" not in os.environ
try: socket.socket(socket.AF_INET)
except PermissionError: pass
else: raise AssertionError("network open")
if len(sys.argv)>2:
    assert open(sys.argv[2],"rb").read()==b"game"
    try: open(sys.argv[2],"wb")
    except OSError: pass
    else: raise AssertionError("game writable")
"""
        cmd = ["/usr/bin/python3", "-I", "-S", "-c", script, str(sentinel)]
        with patch.dict(os.environ, OMNIS_SECRET="hidden"):
            with devices.sandbox() as (args, fd):
                subprocess.run(args + ["--", *cmd], pass_fds=(fd,), check=True)
            with devices.confined_player(
                cmd + [str(rom)], None, {}, self.c.lib.path, [rom], None, "test"
            ) as (launch, extra):
                subprocess.run(launch, check=True, **extra)

    def test_archive_scanned_twice_then_confirmed(self):
        with zipfile.ZipFile(self.arc, "w") as z:
            z.writestr("sub/Game.gba", b"fixture")
        with patch(
            "downloads.scan", side_effect=["", "test detection"]
        ) as scan, patch.object(
            self.c, "ask", side_effect=["override", "delete", "erase"]
        ) as ask:
            game, _ = self.c.ingest(self.arc)
        self.assertEqual(
            [x.args[0].suffix for x in scan.call_args_list], [".zip", ".gba"]
        )
        self.assertEqual(
            [x.args[0] for x in ask.call_args_list], ["warning", "stored", "erase"]
        )
        self.assertFalse(self.arc.exists())
        self.assertTrue(game["scan_warnings"])
        self.assertEqual(Path(game["path"]).read_bytes(), b"fixture")

    def test_unsafe_archives_cannot_be_overridden(self):
        link = zipfile.ZipInfo("link.gba")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in ("../escape.gba", "/outside.gba", "..\\evil.gba", link):
            with self.subTest(name=name), zipfile.ZipFile(self.arc, "w") as z:
                z.writestr(name, b"invalid")
            with patch("downloads.scan", return_value=""), patch.object(
                self.c, "ask", return_value="skip"
            ) as ask, self.assertRaises(Skipped):
                self.c.ingest(self.arc)
            self.assertNotIn("override", ask.call_args.args[3])
            self.assertFalse(self.c.lib.db["games"])

    def test_extra_executable_is_never_extracted(self):
        with zipfile.ZipFile(self.arc, "w") as z:
            z.writestr("demo.nds", b"test")
            z.writestr("run.sh", b"#!/bin/sh")
        with patch("downloads.scan", return_value=""), patch.object(
            self.c, "ask", return_value="override"
        ) as ask:
            game, _ = self.c.ingest(self.arc)
        ask.assert_called_once()
        self.assertEqual(
            list(Path(game["path"]).parent.iterdir()), [Path(game["path"])]
        )
        self.assertTrue(self.arc.exists())
