"""Integration with real signatures, real YARA and the packaged BIOS."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import downloads, provision
from omniplay import Console, Library

provision.verify_openbios()
print("PASS OpenBIOS hash and sandbox scans", flush=True)
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    console = Console(Library(root / "library"))
    title = root / "Large.iso"
    with title.open("wb") as stream:
        stream.write(b"OMNIS test image")
        stream.truncate((3 << 30) + (2 << 20))
    game, added = console.ingest(title, "ps2", quarantine=root)
    assert added and Path(game["path"]).stat().st_size == title.stat().st_size
    print("PASS 3074 MiB download staging and import", flush=True)
    # A harmless partial marker that matches the bundled YARA test rule.
    with Path(game["path"]).open("r+b") as stream:
        stream.seek(-64, 2)
        stream.write(b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!")
    result = console.recheck(game)
    assert "YARA flagged" in result or "ClamAV flagged" in result or "Infected OMNIS" in result, result
    assert game["scan_blocked"]
    print("PASS last segment blocked", flush=True)
