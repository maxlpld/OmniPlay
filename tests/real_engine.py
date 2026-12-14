"""Headless end-to-end RetroArch/mGBA regression test. No display, BIOS or controller required."""

import tempfile, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omniplay import Library, Console, ROOT
from managed import checkpoint, locate, plan, folder
import subprocess
from unittest.mock import patch

with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    if not locate("gba"):
        sys.exit("Install native retroarch and libretro-mgba.")
    os.environ["XDG_CONFIG_HOME"] = work
    cfg = root / "headless.cfg"
    cfg.write_text(
        'video_driver = "null"\naudio_driver = "null"\ninput_driver = "null"\ninput_joypad_driver = "null"\n'
    )
    lib = Library(root / "library")
    c = Console(lib)
    games = []
    for name in ["One", "Two"]:
        (root / name).mkdir()
        games.append(lib.add(shutil.copy(ROOT / "extras/Beacon.gba", root / name))[0])

    def headless(root, g, *args, **kw):
        cmd = plan(root, g, *args, **kw)
        config = shutil.copy(cfg, folder(root, g, kw.get("player", "owner")))
        return [cmd[0], "-c", str(config), "--max-frames=120", *cmd[1:]]

    with patch("managed.plan", headless):
        for i in [0, 1, 0]:
            g = games[i]
            prior = checkpoint(lib.path, g)
            if prior:
                original = Path(g["path"])
                with patch.object(c, "ask", return_value="keep"), patch(
                    "downloads.scan", return_value=""
                ):
                    c.ingest(original, store=g)
                original.unlink()
                assert checkpoint(lib.path, g) == prior
            c.play(g["id"])
            c.proc.wait(timeout=12)
            c.reap()
            log = c.log("game")
            assert c.last_exit["code"] == 0 and c.last_exit["saved"], log
            assert ("Auto-loading save state" in log) == bool(prior), log
            if prior:
                assert (
                    "Auto-loading save state" in log
                    and "succeeded"
                    in log.split("Auto-loading save state")[1].splitlines()[0]
                ), log
            print("PASS", i, "resumed" if prior else "fresh", "and saved")

        second = c.edit_player({"name": "Guest", "avatar": "forest"})["id"]
        game = games[0]
        for player, resume in ((second, False), ("owner", True), (second, True)):
            other = "owner" if player == second else second
            before = checkpoint(lib.path, game, other)
            assert bool(checkpoint(lib.path, game, player)) == resume
            c.play(game["id"], player=player)
            c.proc.wait(timeout=12)
            c.reap()
            assert c.last_exit["saved"], c.log("game")
            assert ("Auto-loading save state" in c.log("game")) == resume
            assert checkpoint(lib.path, game, other) == before
            print("PASS independent profile", player, "resume", resume)
