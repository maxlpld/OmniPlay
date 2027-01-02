"""Small bounded probes. Never infer a platform from an ISO suffix alone."""

from dataclasses import dataclass
import os, re, subprocess, sys, tempfile
from pathlib import Path


def extend(systems, engines):
    for key, label, ext, other in [
        ("sms", "Master System", "sms", ""),
        ("gg", "Game Gear", "gg", ""),
        ("pce", "PC Engine", "pce", ""),
        ("lynx", "Atari Lynx", "lnx", ""),
        ("a2600", "Atari 2600", "a26", "bin"),
        ("saturn", "Sega Saturn", "", "cue chd iso"),
        ("segacd", "Sega CD", "", "cue chd iso"),
        ("xbox", "Xbox", "xbe", "iso"),
        ("x360", "Xbox 360", "xex", "iso"),
        ("vita", "PS Vita", "vpk", ""),
        ("xone", "Xbox One", "", "xvc iso"),
        ("series", "Xbox Series X|S", "", "xvc iso"),
        ("ps5", "PlayStation 5", "", "pkg bin"),
        ("switch2", "Nintendo Switch 2", "nup", "xci nsp"),
    ]:
        systems[key] = (
            label,
            key,
            ["." + x for x in ext.split()],
            ["." + x for x in other.split()],
        )
        note = "Custom launcher · check title compatibility"
        if key in ["xone", "series", "ps5", "vita"]:
            note = "Catalog only · no built-in playback"
        engines[key] = (label, [], None, ["{rom}"], [], note)
    systems["ps4"][3].append(".pkg")
    systems["ps3"][3].append(".pkg")
    systems["genesis"][2].remove(".md")
    systems["genesis"][3].append(".md")
    for ext in (".xci", ".nsp"):
        systems["switch"][2].remove(ext)
        systems["switch"][3].append(ext)
    engines["dolphin"][1].remove("dolphin")  # KDE file manager
    engines["dolphin"][3][:0] = ["-C", "Dolphin.Display.Fullscreen=True"]
    engines["cemu"][3].insert(0, "-f")
    engines["xbox"][1].append("xemu")
    engines["xbox"][3][:] = ["-full-screen", "-dvd_path", "{rom}"]


def probe(p, choices, systems):
    if not choices:
        return
    ext = p.suffix.lower()
    if len(choices) == 1 and ext != ".md":
        return choices[0]
    if p.is_file():
        with p.open("rb") as f:
            h = f.read(512)
            if "wii" in choices and h[24:28] == bytes.fromhex("5d1c9ea3"):
                return "wii"
            if "gc" in choices and h[28:32] == bytes.fromhex("c2339f3d"):
                return "gc"
            if "genesis" in choices and h[256:260] == b"SEGA":
                return "genesis"
            if ext == ".pkg":
                if h[:4] == b"\x7fCNT":
                    return "ps4"
            if ext == ".iso":
                f.seek(32768)
                block = f.read(128 * 1024)
                if b"PSP_GAME" in block:
                    return "psp"
                if b"SEGA SEGASATURN" in h:
                    return "saturn"
                if b"SEGADISCSYSTEM" in h:
                    return "segacd"
                if b"MICROSOFT*XBOX*MEDIA" in block:
                    if b"default.xbe" in block.lower():
                        return "xbox"
                    if b"default.xex" in block.lower():
                        return "x360"
                if b"PLAYSTATION" in block:
                    f.seek(0)
                    boot = f.read(2**20).upper()
                    if b"BOOT2" in boot or b"CDROM0:" in boot:
                        return "ps2"
                    if b"CDROM:" in boot:
                        return "ps1"
    if p.name.lower() == "eboot.bin":
        if (
            p.parent.name.upper() == "USRDIR"
            and p.parent.parent.name.upper() == "PS3_GAME"
        ):
            return "ps3"
        if (p.parent / "sce_sys" / "param.sfo").is_file():
            return "ps4"
    aliases = {
        "psx": "ps1",
        "gamecube": "gc",
        "xbox360": "x360",
        "megadrive": "genesis",
    }
    for folder in list(p.parents)[:3]:
        tag = re.sub("[^a-z0-9]", "", folder.name.lower())
        for k in choices:
            if aliases.get(tag, tag) in (
                k,
                re.sub("[^a-z0-9]", "", systems[k][0].lower()),
            ):
                return k


def companions(file):
    if file.suffix.lower() == ".wbfs":
        return [
            p
            for i in range(1, 10)
            for ext in (f".wbf{i}", f".WBF{i}")
            if (p := file.with_suffix(ext)).is_file()
        ]
    if file.suffix.lower() not in (".cue", ".m3u", ".gdi"):
        return []
    with file.open("rb") as f:
        if os.fstat(f.fileno()).st_size > 131072:
            raise ValueError("Oversized playlist.")
        lines = f.read(131072).decode("utf-8-sig", "replace").splitlines()
    out = []
    for line in lines:
        if file.suffix.lower() == ".m3u":
            name = line.strip()
            if not name or name.startswith("#"):
                continue
        else:
            m = re.match(
                r'\s*(?:FILE|\d+\s+\d+\s+\d+\s+\d+)\s+(?:"([^"]+)"|(\S+))', line, re.I
            )
            if not m:
                continue
            name = m[1] or m[2]
        relative = Path(name.replace("\\", "/"))
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or ":" in name
            or any(part.startswith(".") for part in relative.parts)
            or len(out) >= 128
            or relative.suffix.lower()
            not in {
                ".bin",
                ".iso",
                ".img",
                ".raw",
                ".wav",
                ".aif",
                ".aiff",
                ".ogg",
                ".flac",
                ".mp3",
                ".ape",
                ".chd",
                ".cue",
                ".gdi",
                ".pbp",
                ".cdi",
                ".mdf",
                ".rvz",
                ".wbfs",
            }
        ):
            raise ValueError("Unsafe companion path or unsupported track.")
        out.append(file.parent / relative)
    return out


def game_files(file):
    files = [file]
    for path in files:
        if not path.is_file() or path.resolve() != path:
            raise ValueError("Missing companion or unsafe link: " + path.name)
        for part in companions(path):
            if part not in files:
                files.append(part)
                if len(files) > 128:
                    raise ValueError("Too many companion files.")
    return files


# Launch-time layout preferences.
DEFAULTS = {
    "device": "pc",
    "layout": "auto",
    "dock": "split",
    "ratio": 1.75,
    "tv": "",
    "remotes": 0,
    "balance": False,
    "sensor": "above",
}
CHOICES = {
    "device": {"pc", "rog-ally", "handheld"},
    "layout": {"auto", "top", "bottom", "equal", "stacked"},
    "dock": {"split", "tv", "handheld"},
    "sensor": {"above", "below"},
}
INTERNAL = re.compile(r"^(?:eDP|LVDS|DSI)(?:-|\d|$)", re.I)
EXTERNAL = re.compile(r"^(?:HDMI|DisplayPort|DP|DVI|VGA|USB-C)(?:-|\d|$)", re.I)


def settings(values=None):
    result = {**DEFAULTS, **(values or {})}
    for key, choices in CHOICES.items():
        if result[key] not in choices:
            raise ValueError("Invalid playing preference.")
    if type(result["remotes"]) is not int or not 0 <= result["remotes"] <= 4:
        raise ValueError("Choose zero to four Wii Remotes.")
    if type(result["balance"]) is not bool or not 1 <= float(result["ratio"]) <= 4:
        raise ValueError("Invalid accessory or screen size.")
    if not isinstance(result["tv"], str) or len(result["tv"]) > 120:
        raise ValueError("Invalid TV connector.")
    return {key: result[key] for key in DEFAULTS}


def wii_options(options):
    """Dolphin CLI layers leave the user's controller profiles intact."""
    overrides = []
    if options["remotes"]:
        overrides += [
            (f"Wiimote.Wiimote{index}.Source", 2)
            for index in range(1, options["remotes"] + 1)
        ]
    if options["balance"]:
        overrides.append(("Wiimote.BalanceBoard.Source", 2))
    if overrides:
        overrides += [
            ("Dolphin.Core.WiimoteContinuousScanning", "True"),
            ("SYSCONF.BT.BAR", int(options["sensor"] == "above")),
        ]
    return [arg for key, value in overrides for arg in ("-C", f"{key}={value}")]


def active_outputs(screens):
    internal = [s for s in screens if INTERNAL.match(s["name"])]
    external = [
        s
        for s in screens
        if EXTERNAL.match(s["name"])
        and not any(s["rect"][:2] == p["rect"][:2] for p in internal)
    ]
    return (internal[0] if len(internal) == 1 else None), external


def layout_plan(options, screens):
    panel, externals = active_outputs(screens)
    tv = next((s for s in externals if s["name"] == options["tv"]), None)
    if tv is None and options["tv"] and len(screens) == 2:
        # Some XWayland compositors publish generic output names. An explicit
        # choice can still identify the TV when two distinct outputs are active.
        candidate = next((s for s in screens if s["name"] == options["tv"]), None)
        if candidate and not INTERNAL.match(candidate["name"]):
            other = next(s for s in screens if s is not candidate)
            if candidate["rect"][:2] != other["rect"][:2] and (
                panel is None or panel == other
            ):
                tv, panel = candidate, other
    if tv is None and len(externals) == 1 and not options["tv"]:
        tv = externals[0]
    use_tv = options["device"] != "pc" and options["dock"] != "handheld" and bool(tv)
    split = use_tv and options["dock"] == "split" and panel is not None
    preferred = tv if use_tv else panel
    if not preferred:
        preferred = next((s for s in screens if s["primary"]), None)
    layout = options["layout"]
    if layout == "auto":
        layout = (
            "stacked"
            if preferred and preferred["rect"][2] < preferred["rect"][3]
            else "top"
        )
    return layout, tv if use_tv else None, panel if split else None


def x11_rectangles(targets, screens):
    if not os.environ.get("DISPLAY"):
        return []
    try:
        output = subprocess.check_output(
            ["xrandr", "--listactivemonitors"], text=True, timeout=2
        )
    except (OSError, subprocess.SubprocessError):
        return []
    monitors = {}
    for line in output.splitlines():
        match = re.search(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)\s+(\S+)\s*$", line)
        if match:
            width, height, x, y = map(int, match.groups()[:4])
            monitors[match[5]] = (x, y, width, height)
    if all(target["name"] in monitors for target in targets):
        rectangles = [monitors[target["name"]] for target in targets]
    elif len(monitors) == len(screens) == 2:
        # Mutter may use XWAYLAND0/1 while Qt Wayland reports connector names.
        # In a two-display layout the ordering along the axis of separation
        # survives uniform and per-monitor scaling.
        def order(rectangles):
            centers = [(r[0] + r[2] / 2, r[1] + r[3] / 2) for r in rectangles]
            axis = max(range(2), key=lambda i: abs(centers[0][i] - centers[1][i]))
            return axis, sorted(range(2), key=lambda i: centers[i][axis])

        qt_rects = [s["rect"] for s in screens]
        x_rects = list(monitors.values())
        qt_axis, qt_order = order(qt_rects)
        x_axis, x_order = order(x_rects)
        if (
            qt_axis != x_axis
            or qt_rects[0][:2] == qt_rects[1][:2]
            or x_rects[0][:2] == x_rects[1][:2]
        ):
            return []
        mapping = {screens[q]["name"]: x_rects[x] for q, x in zip(qt_order, x_order)}
        rectangles = [mapping[t["name"]] for t in targets]
    else:
        return []
    return rectangles if len({r[:2] for r in rectangles}) == len(targets) else []


def config_path(engine, mode, root=None):
    app_id, relative = {
        "melonds": ("net.kuribo64.melonDS", "melonDS/melonDS.toml"),
        "azahar": ("org.azahar_emu.Azahar", "azahar-emu/qt-config.ini"),
    }[engine]
    folder = (
        Path.home() / ".var/app" / app_id / "config"
        if mode == "flatpak"
        else Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    )
    if mode == "private":
        folder = root / "engines/profiles" / app_id / "config"
    if mode == "native" and root:
        folder = root / "engines/profiles" / engine / "config"
    return folder / relative


def layout_values(engine, layout, split, ratio):
    if engine == "melonds":
        values = {
            "Instance0.Window0": {
                "ScreenLayout": "1" if layout == "stacked" else "2",
                "ScreenSizing": (
                    "4" if split else {"top": "1", "bottom": "2"}.get(layout, "0")
                ),
                "ScreenRotation": "0",
                "ScreenSwap": "false",
                "IntegerScaling": "false",
            },
        }
        for index in range(1, 4):
            values[f"Instance0.Window{index}"] = {"Enabled": "false"}
        if split:
            # melonDS 1.1 can hang when creating a second GL context at
            # startup (upstream #2708). Keep split launches on software.
            values["Screen"] = {"UseGL": "false"}
            values["3D"] = {"Renderer": "0"}
            values["Instance0.Window1"] = {
                "Enabled": "true",
                "ScreenLayout": "2",
                "ScreenSizing": "5",
                "ScreenRotation": "0",
                "ScreenSwap": "false",
                "IntegerScaling": "false",
            }
        return values
    values = {
        "Layout": {
            "layout_option": (
                "4" if split else {"stacked": "0", "equal": "3"}.get(layout, "2")
            ),
            "swap_screen": "true" if layout == "bottom" and not split else "false",
            "large_screen_proportion": str(float(ratio)),
            "small_screen_position": "1",
        },
        "UI": {"singleWindowMode": "true", "pauseWhenInBackground": "false"},
    }
    # Qt's default flags can override a value even if it appears in the INI.
    for section in values.values():
        section.update({key + r"\default": "false" for key in tuple(section)})
    return values


def change_sections(contents, values):
    """Change only the requested scalar keys and preserve unrelated settings."""
    lines = contents.splitlines(keepends=True)
    previous = {}
    for name, keys in values.items():
        starts = [i for i, line in enumerate(lines) if line.strip() == f"[{name}]"]
        if len(starts) > 1:
            raise ValueError(f"Duplicate configuration section {name}")
        if not starts:
            if not any(v is not None for v in keys.values()):
                continue
            lines.extend([f"\n[{name}]\n"])
            starts = [len(lines) - 1]
        start = starts[0] + 1
        end = next(
            (i for i in range(start, len(lines)) if lines[i].lstrip().startswith("[")),
            len(lines),
        )
        seen = {}
        updated = []
        for line in lines[start:end]:
            key, equal, value = line.partition("=")
            key = key.strip()
            if equal and key in keys:
                seen[key] = value.strip()
            else:
                updated.append(line.rstrip("\n") + "\n")
        updated.extend(
            f"{key} = {value}\n" for key, value in keys.items() if value is not None
        )
        lines[start:end] = updated
        previous[name] = {key: seen.get(key) for key in keys}
    return "".join(lines), previous


@dataclass
class ConfigPatch:
    path: Path
    values: dict
    original: str = ""
    previous: dict = None
    applied: str = ""
    existed: bool = False

    def write(self, contents):
        if self.path.parent.resolve() != self.path.parent:
            raise ValueError("Unsafe layout configuration path")
        if self.path.suffix == ".toml":
            try:
                import tomllib
            except ImportError as exc:
                raise ValueError(
                    "Automatic melonDS layouts need Python 3.11 or newer"
                ) from exc
            tomllib.loads(contents)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.path.parent, mode="w", delete=False
        ) as file:
            temporary = Path(file.name)
            try:
                file.write(contents)
                file.close()
                temporary.replace(self.path)
            finally:
                temporary.unlink(missing_ok=True)

    def apply(self):
        self.existed = self.path.is_file()
        if self.path.resolve() != self.path:
            raise ValueError("External emulator configuration link")
        self.original = self.path.read_text() if self.existed else ""
        self.applied, self.previous = change_sections(self.original, self.values)
        self.write(self.applied)

    def restore(self):
        current = self.path.read_text()
        if current == self.applied:
            if self.existed:
                self.write(self.original)
            else:
                self.path.unlink()
        else:
            self.write(change_sections(current, self.previous)[0])


def prepare(engine, command, mode, options, screens, root=None, fullscreen=True):
    layout, tv, panel = layout_plan(options, screens)
    targets = [s for s in (tv, panel) if s]
    handheld, external = active_outputs(screens)
    on_handheld = (
        options["device"] != "pc"
        and options["dock"] == "handheld"
        and handheld
        and external
    )
    if on_handheld:
        targets = [handheld]
    rectangles = x11_rectangles(targets, screens) if targets else []
    status = "Both screens on one display"
    if rectangles:
        if on_handheld:
            status = "Both screens on handheld"
        else:
            status = (
                "Top screen on TV · touch screen on handheld"
                if panel
                else "Both screens on TV"
            )
    elif targets:
        status += " · automatic display placement unavailable in this session"
    path = config_path(engine, mode, root)
    if engine == "melonds" and not path.exists() and path.with_suffix(".ini").exists():
        return command, None, [], "Open melonDS once to migrate its legacy settings."
    if engine == "melonds" and mode == "native" and not path.exists():
        return command, None, [], "Open melonDS 1.x once to create its layout settings."
    values = layout_values(engine, layout, bool(panel and rectangles), options["ratio"])
    if (
        engine == "melonds"
        and options["layout"] == "auto"
        and layout == "top"
        and not (panel and rectangles)
    ):
        values["Instance0.Window0"]["ScreenSizing"] = "3"
    if engine == "melonds":
        for name in ("Instance0.Window0", "Instance0.Window1"):
            if name in values:
                values[name]["ShowOSD"] = "false"
        if options["device"] == "pc" and options["layout"] == "auto":
            values = {
                "Instance0.Window0": {"ShowOSD": "false"},
                "Instance0.Window1": {"ShowOSD": "false"},
            }
    patch = ConfigPatch(path, values)
    try:
        patch.apply()
    except (OSError, ValueError) as exc:
        return command, None, [], f"Using emulator layout · {exc}"
    if rectangles and mode in ("flatpak", "private"):
        command = [
            *command[:2],
            "--socket=x11",
            "--env=QT_QPA_PLATFORM=xcb",
            *command[2:],
        ]
    if not rectangles and fullscreen:
        command = [*command[:-1], "-f", command[-1]]
    return command, patch, rectangles, status


def place_windows(engine, pid, rectangles, log):
    return subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("devices.py")),
            engine,
            str(pid),
            *(str(component) for rectangle in rectangles for component in rectangle),
        ],
        stdout=log,
        stderr=subprocess.STDOUT,
    )


def check_nup(path):
    """Bound the fixed NUP header before letting the sandbox parse game data."""
    import struct
    with path.open("rb") as stream:
        header = stream.read(128)
        if len(header) == 128 and header[:4] == b"NUP\x01":
            size, _, offset, length = struct.unpack_from("<HHQQ", header, 4)
            blob, total, count, flags = struct.unpack_from("<QQII", header, 56)
            if (size >= 128 and size <= offset and 48 <= length <= blob - offset
                    and blob % 16 == 0 and blob <= total == os.fstat(stream.fileno()).st_size
                    and not flags and count):
                stream.seek(offset)
                if stream.read(8) == struct.pack("<4sI", b"TOC\x01", count):
                    return
    raise ValueError("Invalid or incomplete Switch 2 game. Choose a complete .nup file.")
