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
        with patch("downloads.scan", return_value=""):
            self.c.start_import("import", dict(path=str(self.p), ask_original=True))
            q = self.await_job(True)["prompt"]
            self.assertEqual(q["actions"], ["keep", "delete"])
            self.assertEqual(len(self.c.lib.db["games"]), 1)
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
            self.assertEqual(len(self.c.lib.db["games"]), 1)

    def test_block_without_prompt(self):
        for report in ("test detection", downloads.Detection("signature"), "incomplete"):
            with patch("downloads.scan", return_value=report), patch.object(
                self.c, "ask"
            ) as ask, self.assertRaisesRegex(Skipped, "blocked"):
                self.c.ingest(self.p)
            ask.assert_not_called()
            self.assertTrue(self.p.exists())
            self.assertFalse(self.c.lib.db["games"])
            self.assertFalse(list((self.c.lib.path / "games").iterdir()))

    def test_fast_play_and_manual_check(self):
        with patch("downloads.scan", return_value="") as scan, patch.object(self.c, "_launch"):
            game, _ = self.c.ingest(self.p)
            scan.assert_called_once()
            scan.reset_mock()
            with patch("omniplay.digest") as digest:
                self.c.play(game["id"])
                self.c.play(game["id"])
                scan.assert_not_called()
                digest.assert_not_called()
            self.c.start_import("recheck", {"id": game["id"]})
            self.assertEqual(self.await_job()["message"], "File checks passed")
            scan.assert_called_once()

    def test_old_link_scanned_once(self):
        game, _ = self.c.lib.add(self.p)
        with patch("downloads.scan", return_value="") as scan, patch.object(self.c, "_launch"):
            self.c.play(game["id"])
            self.c.play(game["id"])
            scan.assert_called_once()
            self.p.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "Check files"):
                self.c.play(game["id"])
            scan.assert_called_once()
            self.assertEqual(self.c.recheck(game), "File checks passed")
            self.c.play(game["id"])
            self.assertEqual(scan.call_count, 2)

    def test_positive_rescan_removes_only_managed_game(self):
        import managed
        with patch("downloads.scan", return_value=""), patch.object(self.c, "ask") as ask:
            g, _ = self.c.ingest(self.p)
            ask.assert_not_called()
        saved = managed.folder(self.c.lib.path, g) / "states" / "progress.auto"
        saved.parent.mkdir(parents=True)
        saved.write_bytes(b"progress")
        with patch("downloads.scan", return_value="incomplete"):
            self.assertIn("blocked", self.c.recheck(g))
        self.assertTrue(Path(g["path"]).is_file())
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.c.play(g["id"])
        with patch("downloads.scan", return_value=downloads.Detection("signature")):
            self.assertIn("removed", self.c.recheck(g))
        self.assertFalse(Path(g["path"]).parent.exists())
        self.assertTrue(self.p.is_file())
        self.assertEqual(saved.read_bytes(), b"progress")
        self.assertFalse(self.c.lib.db["games"])
        self.assertFalse(self.c.job.get("running"))
        with patch("downloads.scan", return_value=""):
            restored, _ = self.c.ingest(self.p)
        self.assertEqual(managed.folder(self.c.lib.path, restored), saved.parent.parent)

    def test_linked_detection_never_deletes_external_game(self):
        g, _ = self.c.lib.add(self.p)
        with patch("downloads.scan", return_value=downloads.Detection("signature")), self.assertRaisesRegex(ValueError, "blocked"):
            self.c.play(g["id"])
        self.assertTrue(self.p.is_file())
        self.assertTrue(g["scan_blocked"])

    def test_scan_classification(self):
        for name, positive in (("Heuristics.Limits.Exceeded", False), ("Test.Signature", True)):
            def report(path, action, out, limit):
                if action == "scan":
                    out.write(("/input: " + name + " FOUND").encode())
                    return 1, ""
                if action == "mime":
                    out.write(b"application/octet-stream")
                return 0, ""
            with patch("downloads.worker", report), patch.object(downloads, "SCANNER", self.p), patch.object(downloads, "DATABASE", self.root):
                result = downloads.scan(self.p, {})
                self.assertTrue(result)
                self.assertEqual(isinstance(result, downloads.Detection), positive)

    def test_corrupt_copy_cannot_delete_source(self):
        self.c.job["ask_original"] = True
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
        prompt.assert_not_called()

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

        def fake_download(url, folder, *args):
            target = folder / inbox.name
            target.write_bytes(inbox.read_bytes())
            return target

        with patch("downloads.fetch", side_effect=fake_download), patch(
            "downloads.scan", return_value="test alert"
        ) as scan, patch.object(self.c, "ask", return_value="skip"):
            for kind in ("startup", "inbox", "scan", "download"):
                self.c.start_import(
                    kind, dict(path=self.c.inbox, url="https://example.org/test.gba")
                )
                self.await_job()
                self.assertFalse(self.c.lib.db["games"])
            self.assertEqual(scan.call_count, 4)

    def test_strict_download_skips_even_if_user_would_override(self):
        for warning in (
            "YARA flagged Host_application",
            "Scan incomplete.",
            "unexpected type",
        ):
            temp = tempfile.TemporaryDirectory(dir=self.c.lib.path)
            source = Path(temp.name) / "Sample.nds"
            source.write_bytes(b"fixture")
            with patch.object(self.c, "ask", side_effect=[source.name]) as ask, patch(
                "downloads.scan", return_value=warning
            ):
                self.c.start_import("brave", {}, temp)
                job = self.await_job()
                ask.assert_called_once()
            self.assertIn("blocked", job["message"])
            self.assertFalse(source.exists())
            self.assertFalse(self.c.lib.db["games"])

    def test_browser_import_ignores_neighbors_and_blocks_modified_game(self):
        temp = tempfile.TemporaryDirectory(dir=self.c.lib.path)
        source = Path(temp.name) / "Sample.nds"
        source.write_bytes(b"fixture")
        source.with_suffix(".sav").write_bytes(b"not selected")
        with patch.object(self.c, "ask", return_value=source.name), patch(
            "downloads.scan", return_value=""
        ):
            self.c.start_import("brave", {}, temp)
            job = self.await_job()
        game = self.c.lib.game(job["game"])
        stored = Path(game["path"])
        self.assertEqual(stored.read_bytes(), b"fixture")
        self.assertFalse(stored.with_suffix(".sav").exists())
        self.assertFalse(source.exists())
        stored.write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "Playback blocked"):
            self.c.play(game["id"])
        with patch("downloads.scan", return_value=""):
            self.assertIn("checksum changed", self.c.recheck(game))

    def test_large_extracted_game_uses_regular_scan_gate(self):
        temp = tempfile.TemporaryDirectory(dir=self.c.lib.path)
        source = Path(temp.name) / "Sample.zip"
        source.write_bytes(b"fixture")
        entry = (0, "Sample.iso", 8 << 30)
        with patch.object(self.c, "ask", return_value=source.name), patch(
            "downloads.scan", return_value=""
        ), patch("downloads.inspect_archive", return_value=(entry, 1)), patch(
            "downloads.extract", side_effect=ValueError("test extraction stopped")
        ) as extract:
            self.c.start_import("brave", {}, temp)
            job = self.await_job()
        extract.assert_called_once()
        self.assertIn("test extraction stopped", job["message"])
        self.assertFalse(source.exists())

    def test_segments_and_overlap(self):
        self.p.write_bytes(bytes(range(150)))
        for marker in (None, bytes(range(60, 70)), bytes(range(140, 150))):
            seen = []
            def worker(path, action, out, limit):
                data = path.read_bytes()
                if action == "scan":
                    seen.append(data)
                    out.write(b"/input: OK")
                if action == "yara" and marker and marker in data:
                    out.write(b"Antivirus_test_marker /input")
                if action == "mime":
                    self.assertEqual(path, self.p)
                    out.write(b"application/octet-stream")
                return 0, ""
            with patch.multiple(downloads, SCAN_BLOCK=64, OVERLAP=12,
                                SCANNER=self.p, DATABASE=self.root, worker=worker):
                warning = downloads.scan(self.p, {})
            if marker:
                self.assertIn("YARA flagged", warning)
            else:
                self.assertFalse(warning)
                self.assertEqual(seen, [bytes(range(64)), bytes(range(52,128)), bytes(range(116,150))])

    def test_incomplete_chunk_blocks(self):
        with patch.multiple(downloads, SCAN_BLOCK=4, OVERLAP=2), patch(
            "downloads._checks", side_effect=["", "Scan incomplete."]):
            self.assertIn("incomplete", downloads.scan(self.p, {}))

    def test_automatic_bios_and_user_files(self):
        from provision import prepare_bios, openbios
        root = self.c.lib.path
        with patch("downloads.scan", return_value="") as scanner:
            prepare_bios("duckstation", "private", root, root, {})
            image = root / "engines/profiles/org.duckstation.DuckStation/data/duckstation/bios/openbios.bin"
            self.assertEqual(image.read_bytes(), openbios())
            image.write_bytes(b"x" * 524288)
            prepare_bios("duckstation", "private", root, root, {})
            self.assertEqual(image.read_bytes(), b"x" * 524288)
            with self.assertRaisesRegex(ValueError, "PS2 needs"):
                prepare_bios("pcsx2", "native", root, root, {})
            original = self.c.inbox / "BIOS/PS2/console.bin"
            original.parent.mkdir(parents=True)
            original.write_bytes(bytes(4 << 20))
            prepare_bios("pcsx2", "native", root, root, {})
            self.assertTrue((root / "engines/profiles/pcsx2/config/PCSX2/bios/console.bin").exists())
            self.assertEqual(scanner.call_count, 3)
            self.assertFalse(self.c.lib.scan(self.c.inbox, "auto", self.c.ingest)["ambiguous"])

    def test_bios_failure_does_not_install(self):
        from provision import prepare_bios
        root = self.c.lib.path
        with patch("downloads.scan", return_value="detected"), self.assertRaisesRegex(ValueError, "blocked"):
            prepare_bios("duckstation", "private", root, root, {})
        self.assertFalse(list(root.rglob("*.bin")))

    def test_browser_accepts_only_regular_complete_entries(self):
        folder = self.root / "incoming"
        folder.mkdir()
        (folder / "link.gba").symlink_to(self.p)
        (folder / "game.zip.crdownload").write_bytes(b"not done")
        (folder / "readme.txt").write_bytes(b"data")
        (folder / "bad\u202e.gba").write_bytes(b"hidden")
        with self.assertRaisesRegex(ValueError, "No complete"):
            self.c.browser_file(folder)

    def test_browser_navigation_target(self):
        for value in ("https://example.org/wiki?section=games#play",
                      "https://example.org:443/index.html"):
            self.assertEqual(devices.browser_start_url(value), value)
        self.assertEqual(devices.browser_start_url("example.org"), "https://example.org")
        self.assertEqual(devices.browser_start_url(), "https://search.brave.com/")
        for value in ("file:///etc/passwd", "http://example.org", "https://example.org:22",
                      "https://user@example.org", "https://example.org/\n--no-sandbox",
                      "--no-sandbox", {"url": "https://example.org"}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                devices.browser_start_url(value)

    def test_browser_requires_network_namespace(self):
        args = (Path("/opt/brave.com/brave/brave"), self.root / "in", 8, 9, self.root)
        with patch("os.getuid", return_value=0), self.assertRaisesRegex(
            ValueError, "rootless"
        ):
            devices.web_command(*args)
        with patch("os.getuid", return_value=1000), patch.object(
            Path, "is_file", return_value=True
        ), patch.object(
            Path,
            "read_text",
            return_value='{"defaultAction":"SCMP_ACT_ERRNO","syscalls":[]}',
        ):
            cmd = devices.web_command(*args, "https://example.org/saved-page")
        self.assertEqual(cmd[-1], "https://example.org/saved-page")
        for setting in (
            "--network=none",
            "--cap-drop=ALL",
            "--userns=keep-id",
            "--read-only",
            "--security-opt=no-new-privileges",
            "--rootfs",
            "--http-proxy=false",
        ):
            self.assertIn(setting, cmd)
        self.assertNotIn("--no-sandbox", cmd)
        self.assertNotIn("--privileged", cmd)
        self.assertEqual(
            [x for x in cmd if x.endswith(":rw")],
            [str(args[1]) + ":/home/player/Downloads:rw"],
        )
        self.assertFalse(
            any("Xauthority" in item or ".X11-unix" in item for item in cmd)
        )

    def test_browser_rejects_nonpublic_addresses_and_mixed_dns(self):
        import socket

        for addr in (
            "127.0.0.1",
            "169.254.169.254",
            "10.0.0.1",
            "192.168.1.1",
            "100.65.1.1",
            "224.1.1.1",
        ):
            with patch.object(
                socket,
                "getaddrinfo",
                return_value=[
                    (0, 0, 0, "", ("1.1.1.1", 443)),
                    (0, 0, 0, "", (addr, 443)),
                ],
            ), self.assertRaises(ValueError):
                devices.public_endpoint("files.example.com")
        for host in ("localhost", "a.local", "home.lan", "a:8080", "a.b/", "a.b\n"):
            with self.assertRaises(ValueError):
                devices.public_endpoint(host)

    def test_scan_runs_all_checks_on_detection(self):
        def fake(path, action, out, limit):
            out.write(
                b"Host_application /input"
                if action == "yara"
                else b"application/x-executable"
            )
            return 0, ""

        with patch.object(downloads, "_clam", return_value="test alert"), patch.object(
            downloads, "worker", side_effect=fake
        ) as run:
            result = downloads.scan(self.p, {})
        self.assertEqual(run.call_count, 2)
        for expected in ("test alert", "YARA", "Unexpected content"):
            self.assertIn(expected, result)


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

    def test_archive_and_payload_must_both_pass(self):
        with zipfile.ZipFile(self.arc, "w") as z:
            z.writestr("sub/Game.gba", b"fixture")
        with patch("downloads.scan", side_effect=["", "test detection"]) as scan, patch.object(self.c, "ask") as ask:
            with self.assertRaises(Skipped):
                self.c.ingest(self.arc)
            ask.assert_not_called()
            self.assertEqual([x.args[0].suffix for x in scan.call_args_list], [".zip", ".gba"])
        self.assertTrue(self.arc.exists())
        self.assertFalse(list((self.c.lib.path / "games").iterdir()))
        with patch("downloads.scan", return_value=""):
            game, _ = self.c.ingest(self.arc)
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
            ask.assert_not_called()
            self.assertFalse(self.c.lib.db["games"])

    def test_extra_executable_is_never_extracted(self):
        with zipfile.ZipFile(self.arc, "w") as z:
            z.writestr("demo.nds", b"test")
            z.writestr("run.sh", b"#!/bin/sh")
        with patch("downloads.scan", return_value=""), patch.object(
            self.c, "ask", return_value="override"
        ) as ask, self.assertRaises(Skipped):
            self.c.ingest(self.arc)
        ask.assert_not_called()
        self.assertFalse(list((self.c.lib.path / "games").iterdir()))
        self.assertTrue(self.arc.exists())
