from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from devices import identify
from omniplay import Console, Library
import platforms as settings


def display(name, rect, primary=False):
    return dict(name=name, rect=rect, primary=primary)


PANEL = display("eDP-1", (0, 0, 1280, 720), True)
TV = display("HDMI-A-1", (1280, 0, 1920, 1080))


class PlaySettingsTests(unittest.TestCase):
    def test_dock_is_opt_in_and_requires_two_outputs(self):
        self.assertEqual(
            settings.layout_plan(settings.settings(), [PANEL, TV]), ("top", None, None)
        )
        preferences = settings.settings({"device": "rog-ally"})
        self.assertEqual(
            settings.layout_plan(preferences, [PANEL]), ("top", None, None)
        )
        mirror = display("HDMI-A-1", PANEL["rect"])
        self.assertEqual(
            settings.layout_plan(preferences, [PANEL, mirror]), ("top", None, None)
        )
        self.assertEqual(
            settings.layout_plan(preferences, [PANEL, TV]), ("top", TV, PANEL)
        )
        self.assertEqual(
            settings.layout_plan({**preferences, "dock": "tv"}, [PANEL, TV]),
            ("top", TV, None),
        )
        self.assertEqual(
            settings.layout_plan({**preferences, "dock": "handheld"}, [PANEL, TV]),
            ("top", None, None),
        )

    def test_selected_xwayland_output(self):
        panel = {**PANEL, "name": "XWAYLAND0"}
        tv = {**TV, "name": "XWAYLAND1"}
        options = settings.settings({"device": "handheld", "tv": tv["name"]})
        self.assertEqual(settings.layout_plan(options, [panel, tv]), ("top", tv, panel))

    def test_x11_uses_active_coordinates(self):
        listing = """Monitors: 2
 0: +*XWAYLAND0 1920/100x1080/75+0+0 XWAYLAND0
 1: +XWAYLAND1 2560/600x1440/400+1920+0 XWAYLAND1
"""
        with patch.dict("os.environ", {"DISPLAY": ":1"}), patch(
            "subprocess.check_output", return_value=listing
        ):
            rects = settings.x11_rectangles([TV, PANEL], [PANEL, TV])
        self.assertEqual(rects, [(1920, 0, 2560, 1440), (0, 0, 1920, 1080)])

    def test_ds_split_and_restoration_preserve_other_settings(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work, "melonDS.toml")
            path.write_text(
                "[Screen]\nUseGL = true\n[3D]\nRenderer = 1\n"
                "[Instance0.Window0]\nScreenLayout = 1\nKeep = true\n"
            )
            patcher = settings.ConfigPatch(
                path, settings.layout_values("melonds", "top", True, 1.75)
            )
            patcher.apply()
            self.assertIn("ScreenSizing = 4", path.read_text())
            self.assertIn("ScreenSizing = 5", path.read_text())
            self.assertIn("UseGL = false", path.read_text())
            self.assertIn("Renderer = 0", path.read_text())
            path.write_text(path.read_text().replace("Keep = true", "Keep = false"))
            patcher.restore()
            self.assertIn("ScreenLayout = 1", path.read_text())
            self.assertIn("Keep = false", path.read_text())
            self.assertIn("UseGL = true", path.read_text())
            self.assertIn("Renderer = 1", path.read_text())
            self.assertNotIn("ScreenSizing", path.read_text())

    def test_3ds_layouts_and_window_detection(self):
        values = settings.layout_values("azahar", "bottom", False, 2.25)["Layout"]
        self.assertEqual(values["swap_screen"], "true")
        self.assertEqual(values["large_screen_proportion"], "2.25")
        self.assertEqual(
            settings.layout_values("azahar", "top", True, 2.25)["Layout"][
                "layout_option"
            ],
            "4",
        )
        self.assertEqual(
            identify("melonds", [(20, "[w2] melonDS"), (19, "[w1] melonDS")], 2),
            [19, 20],
        )
        self.assertEqual(
            identify(
                "azahar",
                [(10, "Azahar | Title"), (12, "Azahar | Title | Secondary Window")],
                2,
            ),
            [10, 12],
        )

    @patch("downloads.scan", return_value="")
    def test_wii_overrides_precede_exec_value(self, scan):
        with tempfile.TemporaryDirectory() as work:
            lib = Library(Path(work, "lib"))
            game = Path(work, "game.wbfs")
            game.touch()
            record, _ = lib.add(str(game), "wii")
            lib.db["play_settings"] = {"remotes": 2, "balance": True, "sensor": "below"}
            with patch(
                "omniplay.flatpaks", return_value={"org.DolphinEmu.dolphin-emu"}
            ), patch("engines.shutil.which", return_value=None), patch(
                "omniplay.subprocess.Popen"
            ) as spawn:
                Console(lib).play(record["id"])
            command = spawn.call_args.args[0]
        self.assertEqual(command[-2:], ["-e", str(game)])
        self.assertIn("Wiimote.Wiimote2.Source=2", command)
        self.assertIn("Wiimote.BalanceBoard.Source=2", command)
        self.assertIn("SYSCONF.BT.BAR=0", command)
        self.assertNotIn("-f", command)
