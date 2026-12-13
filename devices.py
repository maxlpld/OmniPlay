"""In-console controls for Linux displays, controllers and game folders."""

import re, subprocess, os, sys, time, signal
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
    c_uint,
    c_ulong,
    c_void_p,
    byref,
    cast,
    string_at,
)
from pathlib import Path
from engines import candidates
import contextlib, struct, tempfile
from functools import lru_cache


@lru_cache(maxsize=1)
def separate_network():
    # Some nested Linux containers prohibit NETLINK_ROUTE even in a new namespace.
    return (
        subprocess.run(
            [
                "/usr/bin/bwrap",
                "--unshare-net",
                "--ro-bind",
                "/usr",
                "/usr",
                "--symlink",
                "usr/lib64",
                "/lib64",
                "--symlink",
                "usr/lib",
                "/lib",
                "--",
                "/usr/bin/true",
            ],
            capture_output=True,
            timeout=5,
        ).returncode
        == 0
    )


def syscall_filter(game):
    """Classic BPF for the Linux x86-64 release. Never accept compat / x32 calls."""
    if os.uname().machine != "x86_64":
        raise ValueError("Sandbox requires Linux x86-64.")

    def ins(code, value, yes=0, no=0):
        return struct.pack("HBBI", code, yes, no, value)

    deny = ins(6, 0x50001)  # SECCOMP_RET_ERRNO | EPERM
    allow = ins(6, 0x7FFF0000)
    program = (
        ins(32, 4)
        + ins(21, 0xC000003E, 1)
        + deny
        + ins(32, 0)
        + ins(53, 0x40000000, 0, 1)
        + deny
    )
    # ptrace, mount, user namespaces, process_vm, bpf, userfaultfd, io_uring ...
    for nr in (
        101,
        155,
        165,
        166,
        246,
        248,
        249,
        250,
        272,
        298,
        304,
        308,
        310,
        311,
        321,
        323,
        425,
        426,
        427,
        428,
        429,
        430,
        431,
        432,
        438,
        442,
    ):
        program += ins(21, nr, 0, 1) + deny
    # Only local display/audio sockets during play. No sockets at all for parsers.
    if game:
        return (
            program
            + ins(21, 41, 1)
            + allow
            + ins(32, 16)
            + ins(21, 1, 1)
            + deny
            + allow
        )
    return program + ins(21, 41, 0, 1) + deny + allow


@contextlib.contextmanager
def sandbox(game=False):
    if not Path("/usr/bin/bwrap").is_file():
        raise ValueError("Bubblewrap missing. Run the latest OMNIS installer.")
    with tempfile.TemporaryFile() as policy:
        policy.write(syscall_filter(game))
        policy.seek(0)
        args = [
            "/usr/bin/bwrap",
            "--die-with-parent",
            "--unshare-user",
            "--disable-userns",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--cap-drop",
            "ALL",
            "--clearenv",
            "--setenv",
            "PATH",
            "/usr/bin:/bin",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "--ro-bind",
            "/usr",
            "/usr",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--size",
            str(512 << 20),
            "--tmpfs",
            "/tmp",
            "--chdir",
            "/tmp",
            "--seccomp",
            str(policy.fileno()),
        ]
        if separate_network():
            args.append("--unshare-net")
        for folder in ("bin", "sbin", "lib", "lib64"):
            args.extend(["--symlink", "usr/" + folder, "/" + folder])
        yield args, policy.fileno()


@contextlib.contextmanager
def confined_player(cmd, env, extra, root, files, session, engine):
    """Expose one title read-only. Keep desktop secrets and other games out."""
    env = env or os.environ
    with sandbox(True) as (args, fd):

        def mount(path, kind="--ro-bind"):
            path = Path(path)
            if kind == "--bind" and path.resolve() != path:
                raise ValueError("Unsafe writable player path.")
            if path.exists() and not path.is_relative_to("/usr"):
                args.extend([kind, str(path.resolve()), str(path)])

        def var(key, value):
            args.extend(["--setenv", key, str(value)])

        for item in (
            "/etc/ld.so.cache",
            "/etc/fonts",
            "/etc/localtime",
            "/etc/alsa",
            "/etc/pulse",
            "/etc/vulkan",
            "/etc/machine-id",
            "/etc/passwd",
        ):
            mount(item)
        mount(cmd[0])
        for f in files:
            mount(f)
        profile = root / "engines/profiles" / engine
        if session:
            mount(root / "engines/native/usr/share")
            mount(cmd[-2])
            if env.get("OMNIS_CORE"):
                mount(env["OMNIS_CORE"])
                var("OMNIS_CORE", env["OMNIS_CORE"])
                var("OMNIS_FRAME", env["OMNIS_FRAME"])
            mount(
                Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
                / "retroarch/system"
            )
            mount(profile / "system")
            mount(session)
            for sub in ("states", "saves"):
                mount(session / sub, "--bind")
            profile = session / "profile"
        if profile.resolve() != profile:
            raise ValueError("Unsafe player profile path.")
        profile.mkdir(parents=True, mode=0o700, exist_ok=True)
        mount(profile, "--bind")
        var("HOME", profile)
        for name in ("config", "data", "cache"):
            var("XDG_" + name.upper() + "_HOME", profile / name)
        runtime = Path(env.get("XDG_RUNTIME_DIR", "/run/user/" + str(os.getuid())))
        var("XDG_RUNTIME_DIR", runtime)
        args.extend(["--dir", str(runtime)])
        for name in ("pulse/native", "pipewire-0"):
            mount(runtime / name)
        if "OMNIS_FRAME" not in env:
            for name in (
                "DISPLAY",
                "QT_QPA_PLATFORM",
                "SDL_VIDEODRIVER",
                "GDK_BACKEND",
            ):
                if name in env:
                    var(name, env[name])
            display = re.fullmatch(r":(\d+)(?:\.\d+)?", env.get("DISPLAY", ""))
            if display:
                mount("/tmp/.X11-unix/X" + display[1])
                auth = Path(env.get("XAUTHORITY", Path.home() / ".Xauthority"))
                if auth.is_file():
                    mount(auth)
                    var("XAUTHORITY", auth)
            wl = env.get("WAYLAND_DISPLAY", "wayland-0")
            if re.fullmatch(r"wayland-[\w-]+", wl):
                mount(runtime / wl)
                var("WAYLAND_DISPLAY", wl)
            mount("/sys")
            mount("/run/udev/data")
            mount("/dev/dri", "--dev-bind")
            for pad in Path("/dev/input").glob("*/*-joystick"):
                mount(pad.resolve(), "--dev-bind")
        yield args + ["--", *cmd], dict(
            extra, pass_fds=(*extra.get("pass_fds", ()), fd)
        )


def browse(d):
    p = Path(d.get("path") or Path.home()).expanduser().resolve()
    entries = []
    for f in p.iterdir():
        try:
            if f.name.startswith("."):
                continue
            folder = f.is_dir()
            if d.get("art"):
                accepted = f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            else:
                from downloads import archive

                accepted = (
                    os.access(f, os.X_OK)
                    if d.get("exe")
                    else candidates(f) or archive(f)
                )
            if folder or (f.is_file() and accepted):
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


class ClientIdSpec(Structure):
    _fields_ = [("client", c_ulong), ("mask", c_uint)]


class ClientIdValue(Structure):
    _fields_ = [("spec", ClientIdSpec), ("length", c_long), ("value", c_void_p)]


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
            "XWithdrawWindow": (c_int, [c_void_p, c_ulong, c_int]),
            "XReparentWindow": (c_int, [c_void_p, c_ulong, c_ulong, c_int, c_int]),
            "XMapRaised": (c_int, [c_void_p, c_ulong]),
            "XSetInputFocus": (c_int, [c_void_p, c_ulong, c_int, c_ulong]),
            "XGetInputFocus": (c_int, [c_void_p, POINTER(c_ulong), POINTER(c_int)]),
            "XMoveResizeWindow": (
                c_int,
                [c_void_p, c_ulong, c_int, c_int, c_int, c_int],
            ),
            "XGetGeometry": (
                c_int,
                [c_void_p, c_ulong, POINTER(c_ulong)] + [POINTER(c_int)] * 6,
            ),
            "XQueryTree": (
                c_int,
                [
                    c_void_p,
                    c_ulong,
                    POINTER(c_ulong),
                    POINTER(c_ulong),
                    POINTER(POINTER(c_ulong)),
                    POINTER(c_int),
                ],
            ),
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

    def geometry(self, window):
        fields = [c_int() for _ in range(6)]
        if self.lib.XGetGeometry(
            self.display, window, byref(c_ulong()), *(byref(field) for field in fields)
        ):
            return tuple(field.value for field in fields[:4])

    def parent(self, window):
        parent, children = c_ulong(), POINTER(c_ulong)()
        self.lib.XQueryTree(
            self.display,
            window,
            byref(c_ulong()),
            byref(parent),
            byref(children),
            byref(c_int()),
        )
        if children:
            self.lib.XFree(children)
        return parent.value

    def owner(self, window):
        # XRes reports the host PID even when a Flatpak reports PID 2.
        if not hasattr(self, "res"):
            try:
                res = CDLL("libXRes.so.1")
                res.XResQueryClientIds.argtypes = [
                    c_void_p,
                    c_long,
                    POINTER(ClientIdSpec),
                    POINTER(c_long),
                    POINTER(POINTER(ClientIdValue)),
                ]
                res.XResGetClientPid.argtypes = [POINTER(ClientIdValue)]
                res.XResClientIdsDestroy.argtypes = [c_long, POINTER(ClientIdValue)]
                self.res = res
            except (OSError, AttributeError):
                self.res = None
        if self.res:
            ids, count = POINTER(ClientIdValue)(), c_long()
            self.res.XResQueryClientIds(
                self.display,
                1,
                byref(ClientIdSpec(window, 2)),
                byref(count),
                byref(ids),
            )
            if ids:
                try:
                    for i in range(count.value):
                        pid = self.res.XResGetClientPid(byref(ids[i]))
                        if pid > 0:
                            return pid
                finally:
                    self.res.XResClientIdsDestroy(count, ids)
        return next(iter(self.property(window, "_NET_WM_PID")), None)

    def close_client(self, window):
        atom = self.atom("WM_DELETE_WINDOW")
        if atom in self.property(window, "WM_PROTOCOLS"):
            event = Event()
            event.message = ClientMessage(
                33,
                0,
                1,
                self.display,
                window,
                self.atom("WM_PROTOCOLS"),
                32,
                (c_long * 5)(atom),
            )
            self.lib.XSendEvent(self.display, window, 0, 0, byref(event))
            self.lib.XFlush(self.display)


def process_ids(pid, namespaces=True):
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
            if not namespaces:
                continue
            for line in (proc / "status").read_text().splitlines():
                if line.startswith("NSpid:"):
                    result.update(map(int, line.split()[1:]))
        except OSError:
            continue
    return result


def game_window(x11, pid):
    owned = process_ids(pid, namespaces=False)
    normal = x11.atom("_NET_WM_WINDOW_TYPE_NORMAL")
    choices = []
    for window in x11.property(x11.root, "_NET_CLIENT_LIST"):
        types = x11.property(window, "_NET_WM_WINDOW_TYPE")
        if types and types[0] != normal:
            continue
        if x11.property(window, "WM_TRANSIENT_FOR") or x11.owner(window) not in owned:
            continue
        geometry = x11.geometry(window)
        if geometry and geometry[2] >= 200 and geometry[3] >= 120:
            choices.append((geometry[2] * geometry[3], window))
    return max(choices)[1] if choices else None


def host_game(pid, host):
    """Run outside Qt so our X error handler cannot interfere with Qt's."""
    x11 = X11()
    display = x11.display
    requested = False

    def request_close(*_):
        nonlocal requested
        requested = True

    signal.signal(signal.SIGUSR1, request_close)
    try:
        if not x11.property(x11.root, "_NET_SUPPORTING_WM_CHECK"):
            raise RuntimeError("Window manager does not expose game windows.")
        while Path(f"/proc/{pid}").exists() and x11.geometry(host):
            window = game_window(x11, pid)
            if not window:
                time.sleep(0.15)
                continue
            # Withdraw first so the desktop manager releases its frame.
            x11.lib.XWithdrawWindow(display, window, 0)
            for _ in range(50):
                if x11.parent(window) == x11.root and window not in x11.property(
                    x11.root, "_NET_CLIENT_LIST"
                ):
                    break
                time.sleep(0.02)
            else:
                x11.lib.XMapRaised(display, window)
                raise RuntimeError("Display manager kept control of the game.")
            x11.lib.XReparentWindow(display, window, host, 0, 0)
            x11.lib.XMapRaised(display, window)
            if x11.parent(window) != host:
                raise RuntimeError("Display manager rejected the game window.")
            x11.send(host, "_NET_ACTIVE_WINDOW", 1, 0)
            print("attached", flush=True)
            while x11.parent(window) == host:
                bounds = x11.geometry(host)
                if not bounds:
                    return
                target = (0, 0, bounds[2], bounds[3])
                if x11.geometry(window) != target:
                    x11.lib.XMoveResizeWindow(display, window, *target)
                focus = c_ulong()
                x11.lib.XGetInputFocus(display, byref(focus), byref(c_int()))
                if focus.value == host:
                    x11.lib.XSetInputFocus(display, window, 2, 0)
                if requested:
                    x11.close_client(window)
                    requested = False
                x11.lib.XFlush(display)
                time.sleep(0.075)
            print("detached", flush=True)
    finally:
        x11.close()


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
        if engine == "host":
            host_game(int(pid), coords[0])
        else:
            place(
                engine, int(pid), [coords[i : i + 4] for i in range(0, len(coords), 4)]
            )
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
