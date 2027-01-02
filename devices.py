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

if __name__ != "__main__":
    from engines import candidates
import contextlib, struct, tempfile
import socket, ipaddress, select, threading, json, mmap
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
            if d.get("slot"):
                slot = d["slot"]
                accepted = not f.is_symlink() and (
                    f.name.lower() == slot if slot.endswith(".keys") else
                    f.suffix.lower() in ((".bin", ".rom", ".bios") if slot.endswith(".bin")
                                         else (Path(slot).suffix.lower(),)))
            elif d.get("art"):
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
            # A Flatpak helper or emulator thread can own the render subprocess.
            for children in (proc / "task").glob("*/children"):
                with contextlib.suppress(OSError):
                    stack.extend(map(int, children.read_text().split()))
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
        if types and normal not in types:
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


WEB_SIZE = (1280, 720)
WEB_BYTES = WEB_SIZE[0] * WEB_SIZE[1] * 4
WEB_EVENT = struct.Struct("!iiii")


def fetch_browser(work):
    """Verify the stable APT index and package without changing the host's apt sources."""
    import hashlib, email.utils

    work = work.resolve()

    def get(name, remote, checksum=None):
        destination = work / name
        subprocess.run(
            [
                "curl",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "2",
                "--max-time",
                "360",
                "-fsSL",
                "-o",
                str(destination),
                "https://brave-browser-apt-release.s3.brave.com/" + remote,
            ],
            check=True,
        )
        if checksum:
            h = hashlib.sha256()
            with destination.open("rb") as stream:
                while buf := stream.read(1 << 20):
                    h.update(buf)
            if h.hexdigest() != checksum:
                raise ValueError("Brave checksum mismatch: " + name)
        return destination

    key = get(
        "release.gpg",
        "brave-browser-archive-keyring.gpg",
        "c85e85aa3d1783ffaa649ee8dbbc22af7f87192d304602d37e3018226b394788",
    )
    release = get("InRelease", "dists/stable/InRelease")
    verified = work / "Release"
    subprocess.run(
        ["gpgv", "--keyring", str(key), "--output", str(verified), str(release)],
        check=True,
    )
    manifest = verified.read_text()
    stamp = email.utils.parsedate_to_datetime(
        re.search(r"^Date: (.+)$", manifest, re.M)[1]
    ).timestamp()
    if not -86400 < time.time() - stamp < 30 * 86400:
        raise ValueError("Brave package index is out of date.")
    checksum = re.search(
        r"^ ([0-9a-f]{64})\s+\d+ main/binary-amd64/Packages$", manifest, re.M
    )[1]
    index = get("Packages", "dists/stable/main/binary-amd64/Packages", checksum)
    newest = None
    for stanza in index.read_text().split("\n\n"):
        fields = dict(re.findall(r"^([A-Za-z0-9-]+): (.*)$", stanza, re.M))
        if (
            fields.get("Package") != "brave-browser"
            or fields.get("Architecture") != "amd64"
        ):
            continue
        if (
            not newest
            or subprocess.run(
                [
                    "dpkg",
                    "--compare-versions",
                    fields["Version"],
                    "gt",
                    newest["Version"],
                ]
            ).returncode
            == 0
        ):
            newest = fields
    if not newest or not re.fullmatch(
        r"pool/main/b/brave-browser/brave-browser_[\w.+~-]+_amd64.deb",
        newest["Filename"],
    ):
        raise ValueError("No compatible stable Brave package.")
    get("brave.deb", newest["Filename"], newest["SHA256"])


def _relay(a, b):
    a.settimeout(30)
    b.settimeout(30)
    while True:
        ready, _, _ = select.select([a, b], [], [], 90)
        if not ready:
            return
        for src in ready:
            data = src.recv(65536)
            if not data:
                return
            (b if src is a else a).sendall(data)


def public_endpoint(host):
    """Resolve once and connect to the vetted address. Never accept a client IP override."""
    host = host.lower()
    if (
        len(host) > 253
        or "." not in host
        or host.endswith(
            (
                ".local",
                ".internal",
                ".localhost",
                ".lan",
                ".home",
                ".onion",
                ".arpa",
                ".invalid",
                ".test",
            )
        )
        or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in host.split(".")
        )
    ):
        raise ValueError("Invalid address")
    addresses = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    for _, _, _, _, (addr, _) in addresses:
        ip = ipaddress.ip_address(addr)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            raise ValueError("Private destination")
    return addresses[0][4][0]


def _tunnel(client, slots):
    try:
        with client:
            client.settimeout(8)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = client.recv(2048)
                if not chunk or len(data) + len(chunk) > 16384:
                    return
                data += chunk
            headers, rest = data.split(b"\r\n\r\n", 1)
            match = re.fullmatch(
                rb"CONNECT ([a-zA-Z0-9.-]{1,253}):443 HTTP/1\.[01]",
                headers.split(b"\r\n", 1)[0],
            )
            if not match or rest:
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                return
            address = public_endpoint(match[1].decode("ascii"))
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as peer:
                peer.settimeout(10)
                peer.connect((address, 443))
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                _relay(client, peer)
    except (OSError, ValueError, IndexError):
        pass
    finally:
        slots.release()


def _broker(channel):
    # The child only ever receives Unix stream endpoints. No host IP sockets.
    slots = threading.BoundedSemaphore(32)
    with channel, contextlib.suppress(OSError):
        while channel.recv(1) == b"C":
            if not slots.acquire(timeout=10):
                return
            local, remote = socket.socketpair()
            with remote:
                socket.send_fds(channel, [b"C"], [remote.fileno()])
            threading.Thread(target=_tunnel, args=(local, slots), daemon=True).start()


def _browser_proxy(channel):
    def forward(conn, fd):
        with conn, socket.socket(fileno=fd) as peer, contextlib.suppress(OSError):
            _relay(conn, peer)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 8181))
        listener.listen(32)
        while True:
            client, _ = listener.accept()
            channel.sendall(b"C")
            _, fds, _, _ = socket.recv_fds(channel, 1, 1)
            if not fds:
                client.close()
                return
            threading.Thread(target=forward, args=(client, fds[0]), daemon=True).start()


def _virtual_display(frame_fd, program):
    """Run inside the private namespace. Only fixed-size raw pixels go to Qt."""
    directory = Path("/tmp/screen")
    directory.mkdir(mode=0o700)
    screen = directory / "Xvfb_screen0"
    server = subprocess.Popen(
        [
            "/usr/bin/Xvfb",
            ":88",
            "-screen",
            "0",
            "1280x720x24",
            "-fbdir",
            str(directory),
            "-noreset",
            "-nolisten",
            "tcp",
        ],
        stdin=subprocess.DEVNULL,
    )
    try:
        for _ in range(150):
            if server.poll() is not None:
                raise RuntimeError("Virtual display could not start.")
            if screen.exists() and screen.stat().st_size > WEB_BYTES:
                try:
                    x = X11()
                    break
                except RuntimeError:
                    pass
            time.sleep(0.025)
        else:
            raise RuntimeError("No private display.")
        test = CDLL("libXtst.so.6")
        for name in (
            "XTestFakeButtonEvent",
            "XTestFakeKeyEvent",
            "XTestFakeMotionEvent",
        ):
            getattr(test, name).argtypes = (
                [c_void_p, c_int, c_int, c_ulong]
                if name != "XTestFakeMotionEvent"
                else [c_void_p, c_int, c_int, c_int, c_ulong]
            )
        x.lib.XKeysymToKeycode.argtypes = [c_void_p, c_ulong]
        x.lib.XKeysymToKeycode.restype = c_ubyte
        display = x.display
        with open(screen, "rb") as stream, mmap.mmap(
            stream.fileno(), 0, access=mmap.ACCESS_READ
        ) as pixels, mmap.mmap(frame_fd, WEB_BYTES) as target:
            proc = subprocess.Popen(program, stdin=subprocess.DEVNULL)
            start = time.monotonic()
            while proc.poll() is None and server.poll() is None:
                target[:] = pixels[-WEB_BYTES:]
                if time.monotonic() - start < 5:
                    # Xvfb has no desktop or window manager.
                    children = POINTER(c_ulong)()
                    n = c_int()
                    x.lib.XQueryTree(
                        display,
                        x.root,
                        byref(c_ulong()),
                        byref(c_ulong()),
                        byref(children),
                        byref(n),
                    )
                    for i in range(n.value - 1, -1, -1):
                        w = children[i]
                        geo = x.geometry(w)
                        if geo and geo[2] >= 700 and geo[3] >= 400:
                            x.lib.XSetInputFocus(display, w, 2, 0)
                            break
                    if children:
                        x.lib.XFree(children)
                ready, _, _ = select.select([0], [], [], 0.045)
                if ready:
                    data = os.read(0, WEB_EVENT.size * 128)
                    if not data:
                        return
                    for kind, a, b, c in WEB_EVENT.iter_unpack(data):
                        if kind == 0:
                            test.XTestFakeMotionEvent(display, 0, a, b, 0)
                        elif kind == 1:
                            test.XTestFakeButtonEvent(display, a, b, 0)
                        elif kind == 2:
                            code = x.lib.XKeysymToKeycode(display, a)
                            if code:
                                test.XTestFakeKeyEvent(display, code, b, 0)
                        elif kind == 3:
                            # Translate typed characters using the private display's US map.
                            key = chr(a)
                            shifted = '~!@#$%^&*()_+{}|:"<>?'
                            if key in shifted:
                                key = "\x601234567890-=[]\\;',./"[shifted.index(key)]
                            code = x.lib.XKeysymToKeycode(display, ord(key.lower()[0]))
                            if code:
                                shift = chr(a) in shifted or chr(a).isupper()
                                if shift:
                                    test.XTestFakeKeyEvent(display, 50, 1, 0)
                                test.XTestFakeKeyEvent(display, code, 1, 0)
                                test.XTestFakeKeyEvent(display, code, 0, 0)
                                if shift:
                                    test.XTestFakeKeyEvent(display, 50, 0, 0)
                x.lib.XFlush(display)
            if proc.poll() != 0:
                raise RuntimeError("Brave did not start or closed unexpectedly.")
    finally:
        server.terminate()
        server.wait(timeout=3)


def browser_start_url(value=None):
    """Validate a navigation target without visiting it on the host."""
    from urllib.parse import urlsplit

    if value is None or value == "":
        return "https://search.brave.com/"
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("Enter a valid HTTPS webpage.")
    value = value.strip()
    if not value:
        return browser_start_url()
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValueError("Enter a valid HTTPS webpage.")
    if "://" not in value:
        value = "https://" + value
    try:
        u = urlsplit(value)
        if (u.scheme != "https" or not u.hostname or "." not in u.hostname
                or u.username is not None or u.password is not None
                or u.port not in (None, 443) or not u.netloc.isascii()
                or not re.fullmatch(r"[a-zA-Z0-9.-]+", u.hostname)):
            raise ValueError
    except ValueError:
        raise ValueError("Choose a public HTTPS webpage on port 443.") from None
    # The existing CONNECT broker checks the resolved address on every connection.
    return value


def browser_child(fd, channel, start_url=None):
    import resource, shutil

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    free = shutil.disk_usage("/home/player/Downloads").free
    budget = max(0, free - (512 << 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (budget, budget))
    Path("/tmp/runtime").mkdir(mode=0o700)
    Path("/tmp/.X11-unix").mkdir(mode=0o700)
    profile = Path("/tmp/profile/Default")
    profile.mkdir(parents=True)
    prefs = {
        "download": {
            "default_directory": "/home/player/Downloads",
            "prompt_for_download": False,
            "directory_upgrade": True,
        },
        "credentials_enable_service": False,
        "autofill": {"profile_enabled": False, "credit_card_enabled": False},
        "profile": {
            "password_manager_enabled": False,
            "default_content_setting_values": dict.fromkeys(
                [
                    "geolocation",
                    "notifications",
                    "media_stream_mic",
                    "media_stream_camera",
                    "automatic_downloads",
                    "popups",
                    "clipboard",
                    "midi_sysex",
                ],
                2,
            ),
        },
        "webrtc": {"ip_handling_policy": "disable_non_proxied_udp"},
        "safebrowsing": {"enabled": True},
        "enable_do_not_track": True,
    }
    (profile / "Preferences").write_text(json.dumps(prefs))
    threading.Thread(
        target=_browser_proxy, args=(socket.socket(fileno=channel),), daemon=True
    ).start()
    _virtual_display(
        fd,
        [
            "/opt/brave.com/brave/brave",
            "--user-data-dir=/tmp/profile",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-extensions",
            "--disable-breakpad",
            "--disable-gpu",
            "--disable-quic",
            "--disable-background-networking",
            "--ozone-platform=x11",
            "--window-size=1280,720",
            "--window-position=0,0",
            "--proxy-server=http://127.0.0.1:8181",
            "--proxy-bypass-list=<-loopback>",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--password-store=basic",
            browser_start_url(start_url),
        ],
    )


def web_env():
    return dict(
        PATH="/usr/bin:/bin",
        HOME=str(Path.home()),
        XDG_RUNTIME_DIR=os.environ.get(
            "XDG_RUNTIME_DIR", "/run/user/" + str(os.getuid())
        ),
    )


def web_command(executable, folder, frame, channel, work, start_url=None):
    """Use a rootless container with a separate UID map for Chromium."""
    if start_url:
        start_url = browser_start_url(start_url)
    if os.getuid() == 0 or not Path("/usr/bin/podman").is_file():
        raise ValueError("Brave needs rootless Podman. Run the latest OMNIS installer.")
    work = Path(work)
    root = work / "root"
    root.mkdir(mode=0o700)
    for name in ("bin", "sbin", "lib", "lib64"):
        (root / name).symlink_to("usr/" + name)
    # Create all mount points as the desktop user, including their ancestors.
    # Container root maps to a subordinate ID which cannot own the cleanup.
    for path in (
        "etc/ssl/certs",
        "etc/fonts",
        "etc/ca-certificates",
        "etc/X11/xkb",
        "usr",
        "opt/brave.com/brave",
        "home/player/Downloads",
        "dev/shm",
        "dev/pts",
        "dev/mqueue",
        "tmp",
        "sys/fs/cgroup",
        "proc",
        "run",
    ):
        (root / path).mkdir(parents=True, exist_ok=True)
    (root / "etc/passwd").write_text(
        f"player:x:{os.getuid()}:{os.getgid()}::/home/player:/bin/false\n"
    )
    (root / "etc/group").write_text(f"player:x:{os.getgid()}:\n")
    # Preserve the distro filter and allow the isolated browser to build its
    # own child namespaces. Never install a policy on the host.
    policy = json.loads(Path("/usr/share/containers/seccomp.json").read_text())
    if not policy["defaultAction"].startswith("SCMP_ACT_ERRNO"):
        raise ValueError("Unsupported container policy.")
    policy["syscalls"].append(
        {"names": ["clone", "unshare", "chroot"], "action": "SCMP_ACT_ALLOW"}
    )
    seccomp = work / "browser-seccomp.json"
    seccomp.write_text(json.dumps(policy))
    args = [
        "/usr/bin/podman",
        "--runtime=crun",
        "run",
        "--rm",
        "--interactive",
        "--rootfs",
        "--read-only",
        "--read-only-tmpfs=false",
        "--userns=keep-id",
        "--network=none",
        "--ipc=private",
        "--pid=private",
        "--no-hosts",
        "--http-proxy=false",
        "--hostname=omnis",
        "--cap-drop=ALL",
        # Chromium confines its child in a new root in the inner user namespace.
        "--cap-add=SYS_CHROOT",
        "--security-opt=no-new-privileges",
        "--security-opt=seccomp=" + str(seccomp),
        "--tmpfs=/tmp:rw,size=768m,nosuid,nodev,mode=1777",
        "--shm-size=128m",
        "--pids-limit=384",
        "--timeout=3600",
        "--workdir=/tmp",
        f"--preserve-fd={frame},{channel}",
        "--log-driver=none",
        "--env=HOME=/home/player",
        "--env=DISPLAY=:88",
        "--env=PATH=/usr/bin:/bin",
        "--env=LANG=C.UTF-8",
        "--env=XDG_RUNTIME_DIR=/tmp/runtime",
        "--env=XDG_CONFIG_HOME=/tmp/config",
        "--env=XDG_CACHE_HOME=/tmp/cache",
        "--env=XDG_DATA_HOME=/tmp/data",
    ]
    for path in (
        "/usr",
        "/etc/fonts",
        "/etc/ld.so.cache",
        "/etc/ssl/certs",
        "/etc/ca-certificates",
        "/etc/X11/xkb",
    ):
        if Path(path).exists():
            args += ["--volume", f"{path}:{path}:ro"]
    for path in (executable, folder, Path(__file__)):
        if ":" in str(path) or "," in str(path):
            raise ValueError("Invalid browser mount.")
    args += [
        "--volume",
        f"{executable.parent}:/opt/brave.com/brave:ro",
        "--volume",
        f"{Path(__file__).resolve()}:/browser.py:ro",
        "--volume",
        f"{folder}:/home/player/Downloads:rw",
        str(root),
        "/usr/bin/python3",
        "-I",
        "-S",
        "/browser.py",
        "brave",
        str(frame),
        str(channel),
    ]
    if start_url:
        args.append(start_url)
    return args


def spawn_session(command, **kwargs):
    """Keep the spawning thread alive while Bubblewrap needs its parent.

    On Linux a parent-death signal can fire when the HTTP request thread
    returns. Leave reaping to the regular Popen poll/wait owner.
    """
    from concurrent.futures import Future

    started = Future()

    def run():
        try:
            proc = subprocess.Popen(command, **kwargs)
        except Exception as exc:
            started.set_exception(exc)
            return
        started.set_result(proc)
        with contextlib.suppress(ChildProcessError):
            os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)

    threading.Thread(target=run, daemon=True).start()
    return started.result()


class PrivateBrowser:
    def __init__(self, root, start_url=None):
        import fcntl

        start_url = browser_start_url(start_url)

        executable = Path("/opt/brave.com/brave/brave")
        if not executable.is_file():
            executable = root / "engines/browser/opt/brave.com/brave/brave"
            stamp = root / "engines/browser/verified"
            if not stamp.is_file() or time.time() - stamp.stat().st_mtime > 30 * 86400:
                raise ValueError(
                    "Refresh private Brave with the latest OMNIS installer."
                )
        if not executable.is_file() or executable.resolve() != executable:
            raise ValueError("Brave is missing. Run the latest OMNIS installer.")
        if not Path("/usr/bin/Xvfb").is_file():
            raise ValueError("Missing virtual display. Run the latest OMNIS installer.")
        self.temp = tempfile.TemporaryDirectory(dir=root, prefix=".web-")
        self.folder = Path(self.temp.name)
        self.container = tempfile.TemporaryDirectory(dir=root, prefix=".container-")
        self.proc = None
        self.frame = os.memfd_create(
            "OMNIS browser", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING
        )
        local, remote = socket.socketpair()
        try:
            with remote:
                os.ftruncate(self.frame, WEB_BYTES)
                fcntl.fcntl(
                    self.frame,
                    fcntl.F_ADD_SEALS,
                    fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL,
                )
                args = web_command(
                    executable,
                    self.folder,
                    self.frame,
                    remote.fileno(),
                    self.container.name,
                    start_url,
                )
                self.proc = spawn_session(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    env=web_env(),
                    pass_fds=(self.frame, remote.fileno()),
                    bufsize=0,
                )
                os.set_blocking(self.proc.stdin.fileno(), False)
            threading.Thread(target=_broker, args=(local,), daemon=True).start()
        except Exception:
            local.close()
            self.stop()
            self.temp.cleanup()
            raise

    def stop(self):
        status = None
        if self.proc:
            self.proc.stdin.close()
            status = self.proc.wait(timeout=10)
        self.container.cleanup()
        if self.frame is not None:
            os.close(self.frame)
            self.frame = None
        return status


if __name__ == "__main__":
    try:
        engine, pid, *coords = sys.argv[1:]
        if engine == "brave":
            browser_child(int(pid), int(coords[0]), coords[1] if len(coords) > 1 else None)
        elif engine == "host":
            host_game(int(pid), int(coords[0]))
        else:
            coords = list(map(int, coords))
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
            for folder in (
                data / "engines/flatpak",
                data / "engines/native",
                data / "engines/browser",
                data / "engines/switch2",
            ):
                if folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder)
        if mode == "keep":
            (data / "setup-v3").unlink(missing_ok=True)
            (data / "setup-v4").unlink(missing_ok=True)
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
