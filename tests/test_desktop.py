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
