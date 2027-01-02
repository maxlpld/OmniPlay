"""Integration with Eglantine's real CLI, without copyrighted game data."""
from pathlib import Path
import subprocess, sys, tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import devices, engines, provision
from test_switch2 import sample
from omniplay import Console, Library

with tempfile.TemporaryDirectory() as work:
    root = Path(work).resolve()
    app = Console(Library(root / "library"))
    game = root / "Synthetic game.nup"
    game.write_bytes(sample())
    title, added = app.ingest(game, quarantine=root)
    assert added and title["system"] == "switch2"
    print("PASS scanned Switch 2 sample import", flush=True)
    image = provision.ensure_switch2(app.lib.path, {})
    print("PASS Eglantine asset digest and ClamAV", flush=True)
    cmd, mode = engines.launch_command("switch2", title["path"], {}, set(), switch2_image=image)
    assert mode == "native" and cmd[-3:] == ["-f", "-g", title["path"]]
    with devices.confined_player(cmd[:-3] + ["--help"], None, {}, root, [Path(title["path"])],
                                 None, "switch2") as (launch, opts):
        result = subprocess.run(launch, **opts, capture_output=True, timeout=100)
        output = result.stdout + result.stderr
        print(output[:1400], flush=True)
        assert not result.returncode and b"--game" in output and b"--fullscreen" in output
    print("PASS real Eglantine CLI in offline game sandbox")
