"""In-console controls for Linux displays, controllers and game folders."""

import re, subprocess, os
from pathlib import Path
from engines import candidates


def browse(d):
    p = Path(d.get("path") or Path.home()).expanduser().resolve()
    entries = []
    for f in p.iterdir():
        try:
            if f.name.startswith("."):
                continue
            folder = f.is_dir()
            if folder or (
                f.is_file()
                and (os.access(f, os.X_OK) if d.get("exe") else candidates(f))
            ):
                entries.append(dict(path=str(f), name=f.name, folder=folder))
        except OSError:
            continue
    return dict(
        path=str(p),
        parent=str(p.parent),
        items=sorted(entries, key=lambda r: (not r["folder"], r["name"].lower())),
    )


def bt(*args):
    r = subprocess.run(
        ["bluetoothctl", "--timeout", "15", *args],
        capture_output=True,
        timeout=24,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    if r.returncode:
        raise ValueError(
            (r.stdout + r.stderr).strip()[-320:] or "Bluetooth is unavailable."
        )
    return r.stdout


def bluetooth(d):
    pattern = r"(?:[\da-fA-F]{2}:){5}[\da-fA-F]{2}"
    addr = d.get("address", "")
    if addr:
        if not re.fullmatch(pattern, addr):
            raise ValueError("Invalid controller address")
        if "Paired: yes" not in bt("info", addr):
            bt("pair", addr)
        bt("trust", addr)
        if "Connected: yes" not in bt("info", addr):
            bt("connect", addr)
        if "Connected: yes" not in bt("info", addr):
            raise ValueError("Connection failed. Retry pairing.")
        return dict(connected=True)
    bt("power", "on")
    subprocess.run(
        ["bluetoothctl", "--timeout", "7", "scan", "on"],
        capture_output=True,
        timeout=15,
    )
    return dict(
        devices=[
            dict(address=m[1], name=m[2])
            for m in re.finditer(
                r"^Device (" + pattern + r") (.+)$", bt("devices"), re.M
            )
        ]
    )
