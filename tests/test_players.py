import os, tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
import engines, managed
from omniplay import Library, Console


class Players(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        self.enterContext(patch("downloads.scan", return_value=""))
        self.lib = Library(self.root / "library")
        self.c = Console(self.lib)
        self.enterContext(patch.object(self.c, "ask", return_value="keep"))
        self.source = self.root / "Example.gba"
        self.source.write_bytes(b"fixture")
        self.second = self.c.edit_player(dict(name="Alex", avatar="forest"))["id"]

    def test_choice_enforced_and_names_not_used_as_paths(self):
        g, _ = self.c.ingest(self.source)
        for arg in (None, "../outside", "missing"):
            with self.assertRaises(ValueError):
                self.c.play(g["id"], player=arg)
        self.c.edit_player(dict(id=self.second, name="Renamed", avatar="ice"))
        self.c.edit_player(dict(select=self.second))
        self.assertEqual(Library(self.lib.path).db["player"], self.second)
        with self.assertRaises(ValueError):
            self.c.edit_player(dict(name="renamed", avatar="ocean"))

    def test_legacy_and_resume(self):
        g, _ = self.lib.add(self.source)
        g["last_played"] = 10
        g["runner"] = "managed"
        for key in ["player", "players"]:
            self.lib.db.pop(key)
        self.lib.save()
        old = managed.folder(self.lib.path, g) / "states/Example.state.auto"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"mine")
        c = Console(Library(self.lib.path))
        self.assertTrue(c.state()["games"][0]["resume"])
        guest = c.edit_player(dict(name="Guest", avatar="rose"))
        c.edit_player(dict(select=guest["id"]))
        entry = c.state()["games"][0]
        self.assertFalse(entry["resume"])
        self.assertEqual(entry["last_played"], 0)
        self.assertTrue(entry["legacy"])
        self.assertEqual(old.read_bytes(), b"mine")

    def test_delete_restore_and_purge(self):
        g, _ = self.c.ingest(self.source)
        other = self.root / "Other.gba"
        other.write_bytes(b"different")
        sibling = self.c.ingest(other)[0]
        paths = self.c.save_dirs(g)
        for i, path in enumerate(paths):
            path.mkdir(parents=True)
            (path / "save").write_text(str(i))
        storage = self.c.storage()
        self.assertGreater(storage["free"], 0)
        self.assertEqual(storage["rows"][0], dict(id=g["id"], size=7, saves=2))
        self.c.remove_game(g, "keep")
        self.assertTrue(self.source.exists())
        self.assertFalse(Path(g["path"]).exists())
        changed = self.source.rename(self.root / "Renamed.gba")
        restored = self.c.ingest(changed)[0]
        self.assertEqual(Path(restored["path"]).name, "Example.gba")
        self.assertEqual(self.c.save_dirs(restored), paths)
        for i, path in enumerate(paths):
            self.assertEqual((path / "save").read_text(), str(i))
        self.c.remove_game(restored, "all")
        self.assertFalse(any(path.exists() for path in paths))
        self.assertTrue(Path(sibling["path"]).exists())
        self.assertTrue(changed.exists())

    def test_retained_cleanup_only_for_removed_title(self):
        g, _ = self.c.ingest(self.source)
        location = self.c.save_dirs(g)[1]
        location.mkdir(parents=True)
        (location / "save").write_bytes(b"test")
        self.c.remove_game(g, "keep")
        record = self.c.storage()["retained"][0]
        self.assertEqual(record["size"], 4)
        self.c.forget_saves(record["token"])
        self.assertFalse(location.exists())
        self.assertTrue(self.source.exists())
        with self.assertRaises(ValueError):
            self.c.forget_saves(record["token"])

    def test_block_external_and_rollback(self):
        g, _ = self.lib.add(self.source)
        with self.assertRaises(ValueError):
            self.c.remove_game(g, "all")
        self.c.ingest(self.source, store=g)
        with patch.object(
            self.lib, "save", side_effect=OSError("disk full")
        ), self.assertRaises(OSError):
            self.c.remove_game(g, "keep")
        self.assertTrue(Path(g["path"]).is_file())
        self.assertFalse(self.lib.db["retained"])
        self.assertTrue(self.source.exists())
        fresh = self.lib.game(g["id"])
        fresh["path"] = str(self.source)
        with self.assertRaises(ValueError):
            self.c.remove_game(fresh, "all")
        self.assertTrue(self.source.exists())

    def test_dolphin_separate_configs_and_saves(self):
        p = self.root / "Example.wbfs"
        p.touch()
        g = self.lib.add(p, "wii")[0]
        app = "org.DolphinEmu.dolphin-emu"
        paths = []
        for folder in self.c.save_dirs(g):
            command, _ = engines.launch_command(
                "dolphin", p, {}, set(), folder / "standalone", {app}, True
            )
            user = command[command.index("-u") + 1]
            self.assertTrue(Path(user).is_relative_to(folder))
            self.assertIn("--env=HOME=" + str(Path(user).parent), command)
            paths.append(user)
        self.assertNotEqual(*paths)

    def test_steam_local_library_and_client_dispatch(self):
        steam = self.root / ".local/share/Steam"
        extra = self.root / "Games" / "other"
        (steam / "config").mkdir(parents=True)
        (steam / "steamapps").mkdir()
        (extra / "steamapps").mkdir(parents=True)
        uid = "76561198000000123"
        (steam / "config/loginusers.vdf").write_text(
            '"users" {"' + uid + '" {"PersonaName" "Alex" "MostRecent" "1"}}'
        )
        (steam / "steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders" {"1" {"path" "' + str(extra) + '"}}'
        )
        (extra / "steamapps/appmanifest_42.acf").write_text(
            '"AppState" {"appid" "42" "name" "Test" "StateFlags" "4" "SizeOnDisk" "987"}'
        )
        (extra / "steamapps/appmanifest_46.acf").write_text(
            '"AppState" {"appid" "42; command" "name" "Bad"}'
        )
        self.assertEqual(self.c.steam_connect({})["count"], 1)
        self.assertEqual(self.c.state()["games"][0]["size"], 987)
        with patch("engines.steam_art", return_value=b"\xff\xd8example"):
            self.assertEqual(
                self.c.cover(self.c.steam_games["steam-42"])[2], "image/jpeg"
            )
        with patch(
            "engines.steam_owned",
            return_value={
                "66": dict(
                    name="Cloud", seconds=0, installed=False, size=0, last_played=0
                )
            },
        ):
            self.c.steam_connect(dict(key="secret"))
        self.assertNotIn("secret", self.lib.file.read_text())
        with patch("engines.shutil.which", return_value="/usr/bin/steam"), patch(
            "engines.subprocess.Popen"
        ) as run:
            self.c.play("steam-42", player=self.second)
            self.assertEqual(run.call_args.args[0], ["steam", "steam://run/42"])
            self.c.play("steam-66", player=self.second)
            self.assertEqual(run.call_args.args[0], ["steam", "steam://install/66"])
            with self.assertRaises(ValueError):
                self.c.play("steam-42; command", player=self.second)


if __name__ == "__main__":
    unittest.main()
