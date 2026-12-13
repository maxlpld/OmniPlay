"""In-console controls for Linux displays, controllers and game folders."""

import re, subprocess, os, sys, time
from ctypes import (
    CDLL,
    CFUNCTYPE,
    POINTER,
    Structure,
    Union,
    c_char_p,
    c_int,
    c_long,
    c_ubyte,
    c_ulong,
    c_void_p,
    byref,
    cast,
    string_at,
)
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


# EWMH placement runs in a separate process from Qt WebEngine.
class ClientMessage(Structure):
    _fields_ = [
        ("type", c_int),
        ("serial", c_ulong),
        ("send_event", c_int),
        ("display", c_void_p),
        ("window", c_ulong),
        ("message_type", c_ulong),
        ("format", c_int),
        ("data", c_long * 5),
    ]


class Event(Union):
    _fields_ = [("message", ClientMessage), ("padding", c_long * 24)]


class X11:
    def __init__(self):
        self.lib = CDLL("libX11.so.6")
        signatures = {
            "XOpenDisplay": (c_void_p, [c_char_p]),
            "XDefaultRootWindow": (c_ulong, [c_void_p]),
            "XInternAtom": (c_ulong, [c_void_p, c_char_p, c_int]),
            "XGetWindowProperty": (
                c_int,
                [
                    c_void_p,
                    c_ulong,
                    c_ulong,
                    c_long,
                    c_long,
                    c_int,
                    c_ulong,
                    POINTER(c_ulong),
                    POINTER(c_int),
                    POINTER(c_ulong),
                    POINTER(c_ulong),
                    POINTER(POINTER(c_ubyte)),
                ],
            ),
            "XFree": (c_int, [c_void_p]),
            "XSendEvent": (c_int, [c_void_p, c_ulong, c_int, c_long, POINTER(Event)]),
            "XFlush": (c_int, [c_void_p]),
            "XCloseDisplay": (c_int, [c_void_p]),
        }
        for name, (result, args) in signatures.items():
            method = getattr(self.lib, name)
            method.restype, method.argtypes = result, args
        error_callback = CFUNCTYPE(c_int, c_void_p, c_void_p)
        self.ignore_error = error_callback(lambda *_: 0)
        self.lib.XSetErrorHandler(self.ignore_error)
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("X11 display unavailable")
        self.root = self.lib.XDefaultRootWindow(self.display)
        self.atoms = {}

    def atom(self, name):
        if name not in self.atoms:
            self.atoms[name] = self.lib.XInternAtom(self.display, name.encode(), 0)
        return self.atoms[name]

    def property(self, window, name):
        atom, fmt, size, remaining = c_ulong(), c_int(), c_ulong(), c_ulong()
        data = POINTER(c_ubyte)()
        self.lib.XGetWindowProperty(
            self.display,
            window,
            self.atom(name),
            0,
            4096,
            0,
            0,
            byref(atom),
            byref(fmt),
            byref(size),
            byref(remaining),
            byref(data),
        )
        if not data:
            return ()
        try:
            if fmt.value == 32:
                return tuple(cast(data, POINTER(c_ulong))[i] for i in range(size.value))
            if fmt.value == 8:
                return string_at(data, size.value).decode(errors="replace")
            return ()
        finally:
            self.lib.XFree(data)

    def send(self, window, name, *data):
        event = Event()
        event.message = ClientMessage(
            33, 0, 1, self.display, window, self.atom(name), 32, (c_long * 5)(*data)
        )
        self.lib.XSendEvent(
            self.display, self.root, 0, (1 << 19) | (1 << 20), byref(event)
        )
        self.lib.XFlush(self.display)

    def close(self):
        self.lib.XCloseDisplay(self.display)


def process_ids(pid):
    """Find descendants and their Flatpak namespace PIDs."""
    result = set()
    visited = set()
    stack = [pid]
    while stack:
        process = stack.pop()
        if process in visited:
            continue
        visited.add(process)
        result.add(process)
        proc = Path("/proc") / str(process)
        try:
            stack.extend(
                map(
                    int, (proc / "task" / str(process) / "children").read_text().split()
                )
            )
            for line in (proc / "status").read_text().splitlines():
                if line.startswith("NSpid:"):
                    result.update(map(int, line.split()[1:]))
        except OSError:
            continue
    return result


def identify(engine, windows, count):
    if engine == "melonds":
        main = [
            w for w, title in windows if title.startswith("[w1]") or ":w1]" in title
        ]
        touch = [
            w for w, title in windows if title.startswith("[w2]") or ":w2]" in title
        ]
    else:
        main = [w for w, title in windows if title.endswith("Primary Window")]
        touch = [w for w, title in windows if title.endswith("Secondary Window")]
        if len(windows) == 2 and not main:
            # In single-window mode the top screen lives in Azahar's main
            # window. Only the secondary title has the extra translated suffix.
            first, second = sorted(windows, key=lambda entry: len(entry[1]))
            if second[1].startswith(first[1] + " | "):
                main, touch = [first[0]], [second[0]]
    if count == 1:
        if len(main) == 1:
            return main
        if len(windows) == 1:
            return [windows[0][0]]
    elif len(main) == len(touch) == 1:
        return [main[0], touch[0]]
    return []


def place(engine, pid, rectangles):
    x11 = X11()
    try:
        if not x11.property(x11.root, "_NET_SUPPORTING_WM_CHECK"):
            raise RuntimeError("The display has no EWMH window manager")
        started = time.monotonic()
        while time.monotonic() - started < 22 and Path(f"/proc/{pid}").exists():
            owned = process_ids(pid)
            windows = []
            for window in x11.property(x11.root, "_NET_CLIENT_LIST"):
                if not owned.intersection(x11.property(window, "_NET_WM_PID")):
                    continue
                title = str(x11.property(window, "_NET_WM_NAME"))
                if ("melonDS" if engine == "melonds" else "Azahar") in title:
                    windows.append((window, title))
            ids = identify(engine, windows, len(rectangles))
            if ids:
                fullscreen = x11.atom("_NET_WM_STATE_FULLSCREEN")
                for window, (left, top, width, height) in zip(ids, rectangles):
                    x11.send(window, "_NET_WM_STATE", 0, fullscreen, 0, 1)
                    x11.send(
                        window,
                        "_NET_MOVERESIZE_WINDOW",
                        0x1F00,
                        left + 16,
                        top + 32,
                        max(1, width - 32),
                        max(1, height - 64),
                    )
                time.sleep(0.25)
                for window in reversed(ids):
                    x11.send(window, "_NET_WM_STATE", 1, fullscreen, 0, 1)
                x11.send(ids[0], "_NET_ACTIVE_WINDOW", 1, 0)
                print(
                    "OmniPlay requested fullscreen placement for",
                    rectangles,
                    flush=True,
                )
                return
            time.sleep(0.25)
        raise RuntimeError(
            "Could not identify the emulator windows. Move them manually."
        )
    finally:
        x11.close()


if __name__ == "__main__":
    try:
        engine, pid, *coords = sys.argv[1:]
        coords = list(map(int, coords))
        place(engine, int(pid), [coords[i : i + 4] for i in range(0, len(coords), 4)])
    except (OSError, RuntimeError) as error:
        print("OmniPlay display placement:", error, file=sys.stderr)
        sys.exit(1)


def uninstall(app, mode, check_lock=True):
    """Remove owned installation files. User data goes to the trash."""
    import fcntl
    import shutil

    home = Path.home()
    if app != home / ".local/share/omniplay-app":
        raise ValueError("Run uninstall from the installed OMNIS launcher.")
    data = home / ".local/share/omniplay"
    lock = None
    if check_lock and data.is_dir():
        lock = (data / "instance.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise ValueError(
                "Quit OMNIS before uninstalling from the terminal."
            ) from None
    try:
        if mode == "all":
            for folder in (data, home / "Games/OmniPlay"):
                if folder.exists() or folder.is_symlink():
                    result = subprocess.run(
                        ["gio", "trash", "--", str(folder)],
                        text=True,
                        capture_output=True,
                    )
                    if result.returncode:
                        raise ValueError(
                            result.stderr.strip() or f"Could not trash {folder}"
                        )
        else:
            for folder in (data / "engines/flatpak", data / "engines/native"):
                if folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder)
        if mode == "keep":
            (data / "setup-v3").unlink(missing_ok=True)
        restore_emulator_launchers()
        for path in (
            home / ".local/bin/omniplay",
            home / ".local/share/applications/omniplay.desktop",
            home / ".config/autostart/omniplay.desktop",
        ):
            path.unlink(missing_ok=True)
        for folder in (app, app.with_name("omniplay-app.previous")):
            if folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder)
        print("OMNIS uninstalled.")
    finally:
        if lock:
            lock.close()


LEGACY_ENTRIES = (
    "retroarch.desktop",
    "org.libretro.RetroArch.desktop",
    "com.libretro.RetroArch.desktop",
    "dolphin-emu.desktop",
    "melonDS.desktop",
    "org.azahar_emu.Azahar.desktop",
)
DESKTOP_MASK = "[Desktop Entry]\nType=Application\nName=Emulator\nHidden=true\nX-OmniPlay-Hidden=true\n"


def hide_emulator_launchers():
    from engines import ENGINES

    home = Path.home()
    target = home / ".local/share/applications"
    target.mkdir(parents=True, exist_ok=True)
    roots = [
        Path("/usr/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        home / ".local/share/flatpak/exports/share/applications",
    ]
    names = set(LEGACY_ENTRIES)
    names.update(entry[2] + ".desktop" for entry in ENGINES.values() if entry[2])
    hidden = 0
    for name in sorted(names):
        if any((folder / name).is_file() for folder in roots):
            try:
                with (target / name).open("x") as mask:
                    mask.write(DESKTOP_MASK)
                hidden += 1
            except FileExistsError:
                continue
    return hidden


def restore_emulator_launchers():
    for path in (Path.home() / ".local/share/applications").glob("*.desktop"):
        if not path.is_symlink() and path.stat().st_size == len(DESKTOP_MASK):
            if path.read_text() == DESKTOP_MASK:
                path.unlink()


def migrate_desktop_entry():
    home = Path.home()
    for directory in (home / ".local/share/applications", home / ".config/autostart"):
        entry = directory / "omniplay.desktop"
        if not entry.is_file() or entry.is_symlink():
            continue
        lines = entry.read_text().splitlines()
        legacy_names = ("Name=OmniPlay Console", "Name=OmniPlay")
        if not any(name in lines for name in legacy_names):
            continue
        for index, line in enumerate(lines):
            if line in legacy_names:
                lines[index] = "Name=OMNIS"
            elif (
                directory.name == "applications"
                and line.startswith("Exec=")
                and line.endswith('omniplay" --console')
            ):
                lines[index] = line.removesuffix(" --console")
        entry.write_text("\n".join(lines) + "\n")
