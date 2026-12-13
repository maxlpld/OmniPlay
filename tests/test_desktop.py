from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from devices import uninstall
from downloads import cover_names
from engines import launch_command
from managed import plan


class DesktopTests(unittest.TestCase):
    def test_ds_keyboard_and_clean_launch(self):
        with TemporaryDirectory() as root, patch(
            "managed.locate",
            return_value=("/mock/retroarch", "/mock/desmume_libretro.so"),
        ):
            game = {"id": "game", "system": "nds", "path": "/game.nds"}
            command = plan(Path(root), game, "sharp", fullscreen=False)
            self.assertNotIn("-f", command)
            cfg = next(
                x.split("=", 1)[1] for x in command if x.startswith("--appendconfig=")
            )
            self.assertIn('video_font_enable = "false"', Path(cfg).read_text())
            self.assertIn('input_player1_r2 = "space"', Path(cfg).read_text())
            self.assertIn(
                'desmume_pointer_type = "touch"',
                Path(cfg).with_name("core-options.cfg").read_text(),
            )

    def test_box_art_keeps_revision_and_region(self):
        self.assertEqual(
            cover_names({"path": "/roms/Pokémon - Diamond Version (USA) (Rev 5).nds"}),
            [
                "Pokemon - Diamond Version (USA) (Rev 5)",
                "Pokemon - Diamond Version (USA)",
            ],
        )

    def test_private_launch_uses_private_profile(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            rom = path / "test.nds"
            rom.touch()
            command, mode = launch_command(
                "melonds", rom, {}, set(), path, {"net.kuribo64.melonDS"}
            )
            self.assertEqual(mode, "private")
            self.assertIn("--user", command)
            self.assertIn(
                f"--env=XDG_CONFIG_HOME={path}/engines/profiles/net.kuribo64.melonDS/config",
                command,
            )

    def test_uninstall_keeps_saves_and_external_games(self):
        with TemporaryDirectory() as root, patch(
            "pathlib.Path.home", return_value=Path(root)
        ):
            app = Path(root) / ".local/share/omniplay-app"
            app.mkdir(parents=True)
            data = app.with_name("omniplay")
            (data / "engines/native").mkdir(parents=True)
            (data / "saves").mkdir()
            (data / "saves/save.srm").touch()
            (data / "setup-v3").touch()
            rom = Path(root) / "unrelated.nds"
            rom.touch()
            uninstall(app, "keep")
            self.assertFalse(app.exists())
            self.assertFalse((data / "engines/native").exists())
            self.assertFalse((data / "setup-v3").exists())
            self.assertTrue((data / "saves/save.srm").is_file())
            self.assertTrue(rom.exists())


class ConsolePowerTests(unittest.TestCase):
    def test_power_actions_use_systemd_and_protect_running_games(self):
        from omniplay import Console, Library
        from subprocess import CompletedProcess

        with TemporaryDirectory() as root, patch(
            "pathlib.Path.home", return_value=Path(root)
        ), patch("omniplay.subprocess.run") as run:
            console = Console(Library(Path(root) / "data"))
            with self.assertRaisesRegex(ValueError, "Choose sleep or shutdown"):
                console.device_power("unexpected")
            console.active = "game"
            with self.assertRaisesRegex(ValueError, "Save and exit"):
                console.device_power("shutdown")
            run.assert_not_called()
            console.active = None
            run.return_value = CompletedProcess([], 0)
            console.device_power("sleep")
            self.assertEqual(
                run.call_args.args[0], ["systemctl", "--no-ask-password", "suspend"]
            )
            run.return_value = CompletedProcess([], 1, "", "Access denied")
            with self.assertRaisesRegex(ValueError, "Access denied"):
                console.device_power("shutdown")

    def test_desktop_entry_rename_preserves_existing_launcher(self):
        from devices import migrate_desktop_entry

        with TemporaryDirectory() as root, patch(
            "pathlib.Path.home", return_value=Path(root)
        ):
            base = Path(root)
            entries = [
                base / ".local/share/applications/omniplay.desktop",
                base / ".config/autostart/omniplay.desktop",
            ]
            for entry in entries:
                entry.parent.mkdir(parents=True)
                entry.write_text(
                    '[Desktop Entry]\nName=OmniPlay Console\nExec="/home/user/.local/bin/omniplay" --console\nIcon=applications-games\n'
                )
            migrate_desktop_entry()
            for entry in entries:
                self.assertIn("Name=OMNIS\n", entry.read_text())
                self.assertIn("Icon=applications-games\n", entry.read_text())
            self.assertNotIn("--console", entries[0].read_text())
            self.assertIn("--console", entries[1].read_text())


class PlaybackTests(unittest.TestCase):
    def test_validation(self):
        import managed

        for changes in (
            {"volume": -2},
            {"hud": "north"},
            {"buffer": 2},
            {"keys": {"x": "A"}},
            {"keys": {**managed.CONTROLS, "b": "X"}},
            {"cpu": "invalid"},
        ):
            with self.assertRaises(ValueError):
                managed.preferences(changes)
        self.assertEqual(managed.preferences({"hud": "tr"})["hud"], "tr")

    def test_bridge_uses_existing_save_path_and_private_options(self):
        import managed

        with TemporaryDirectory() as root, patch(
            "managed.locate", return_value=("retroarch", "desmume_libretro.so")
        ):
            root = Path(root)
            game = {"path": "/games/title.nds", "system": "nds"}
            cmd = managed.plan(
                root,
                game,
                "sharp",
                fullscreen=False,
                embedded=True,
                prefs={"buffer": 96},
            )
            cfg = managed.folder(root, game) / "session.cfg"
            self.assertIn('video_driver = "null"', cfg.read_text())
            self.assertIn('audio_latency = "96"', cfg.read_text())
            self.assertIn('global_core_options = "true"', cfg.read_text())
            self.assertIn(
                'desmume_cpu_mode = "jit"', cfg.with_name("integrated.cfg").read_text()
            )
            self.assertIn(str(cfg.parent / "saves"), cfg.read_text())
            self.assertNotIn("-f", cmd)
