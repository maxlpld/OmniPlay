"""Engine adapters. No emulator binaries or game data are bundled."""

from pathlib import Path
import shutil, subprocess, sys

# id: (display name, engine id, unambiguous extensions, extra extensions)
SYSTEMS = {
    "gb": ("Game Boy", "mgba", [".gb"], []),
    "gbc": ("Game Boy Color", "mgba", [".gbc"], []),
    "gba": ("Game Boy Advance", "mgba", [".gba"], []),
    "nes": ("NES", "mesen", [".nes"], []),
    "snes": ("Super Nintendo", "snes9x", [".sfc", ".smc"], []),
    "n64": ("Nintendo 64", "mupen", [".z64", ".n64", ".v64"], []),
    "nds": ("Nintendo DS", "melonds", [".nds"], []),
    "3ds": ("Nintendo 3DS", "azahar", [".3ds", ".cci", ".cxi"], []),
    "gc": ("GameCube", "dolphin", [".gcm"], [".iso", ".rvz", ".gcz"]),
    "wii": ("Wii", "dolphin", [".wbfs"], [".iso", ".rvz", ".gcz"]),
    "wiiu": ("Wii U", "cemu", [".wua", ".wud", ".wux", ".rpx"], []),
    "switch": ("Nintendo Switch", "switch", [".xci", ".nsp"], []),
    "ps1": ("PlayStation", "duckstation", [], [".cue", ".chd", ".iso", ".pbp", ".m3u"]),
    "ps2": ("PlayStation 2", "pcsx2", [], [".iso", ".chd", ".cso", ".bin"]),
    "psp": ("PSP", "ppsspp", [], [".iso", ".cso", ".pbp", ".chd"]),
    "ps3": ("PlayStation 3", "rpcs3", [], [".bin"]),
    "ps4": ("PlayStation 4", "shadps4", [], [".bin"]),
    "genesis": ("Mega Drive / Genesis", "genesis", [".md", ".gen", ".smd"], [".bin"]),
    "dreamcast": ("Dreamcast", "flycast", [".gdi", ".cdi"], [".chd", ".cue"]),
}
# command arguments are arrays, not shell templates. {rom} is one argument.
ENGINES = {
    "mgba": (
        "mGBA",
        ["mgba-qt", "mgba"],
        "io.mgba.mGBA",
        ["{rom}"],
        ["mGBA.app/Contents/MacOS/mGBA"],
        "GB / GBC / GBA",
    ),
    "mesen": ("Mesen", ["Mesen", "mesen"], "ca.mesen.Mesen", ["{rom}"], [], "NES"),
    "snes9x": (
        "Snes9x",
        ["snes9x-gtk", "snes9x"],
        "com.snes9x.Snes9x",
        ["{rom}"],
        [],
        "SNES",
    ),
    "mupen": (
        "Rosalie’s Mupen GUI",
        ["RMG"],
        "com.github.Rosalie241.RMG",
        ["{rom}"],
        [],
        "N64",
    ),
    "melonds": (
        "melonDS",
        ["melonDS", "melonds"],
        "net.kuribo64.melonDS",
        ["{rom}"],
        ["melonDS.app/Contents/MacOS/melonDS"],
        "DS",
    ),
    "azahar": (
        "Azahar",
        ["azahar"],
        "org.azahar_emu.Azahar",
        ["{rom}"],
        ["Azahar.app/Contents/MacOS/azahar"],
        "3DS · decrypted compatible images",
    ),
    "dolphin": (
        "Dolphin",
        ["dolphin-emu", "dolphin"],
        "org.DolphinEmu.dolphin-emu",
        ["-b", "-e", "{rom}"],
        ["Dolphin.app/Contents/MacOS/Dolphin"],
        "GameCube / Wii",
    ),
    "cemu": (
        "Cemu",
        ["cemu", "Cemu"],
        "info.cemu.Cemu",
        ["-g", "{rom}"],
        ["Cemu.app/Contents/MacOS/Cemu"],
        "Wii U",
    ),
    "switch": (
        "Switch engine (custom)",
        [],
        None,
        ["{rom}"],
        [],
        "Switch · configure a compatible engine yourself",
    ),
    "duckstation": (
        "DuckStation",
        ["duckstation-qt", "duckstation"],
        "org.duckstation.DuckStation",
        ["-batch", "-fullscreen", "--", "{rom}"],
        [],
        "PS1 · OpenBIOS included for DuckStation",
    ),
    "pcsx2": (
        "PCSX2",
        ["pcsx2-qt", "pcsx2"],
        "net.pcsx2.PCSX2",
        ["-batch", "-fullscreen", "--", "{rom}"],
        ["PCSX2.app/Contents/MacOS/PCSX2"],
        "PS2 · BIOS required",
    ),
    "ppsspp": (
        "PPSSPP",
        ["PPSSPPSDL", "PPSSPPQt", "ppsspp"],
        "org.ppsspp.PPSSPP",
        ["{rom}"],
        ["PPSSPP.app/Contents/MacOS/PPSSPP"],
        "PSP",
    ),
    "rpcs3": (
        "RPCS3",
        ["rpcs3"],
        "net.rpcs3.RPCS3",
        ["{rom}"],
        ["RPCS3.app/Contents/MacOS/rpcs3"],
        "PS3 · installed firmware / EBOOT.BIN",
    ),
    "shadps4": (
        "shadPS4 (custom)",
        [],
        None,
        ["{rom}"],
        [],
        "PS4 · experimental, configure executable and game entry point",
    ),
    "genesis": (
        "Genesis engine (custom)",
        [],
        None,
        ["{rom}"],
        [],
        "Mega Drive · configure a compatible executable",
    ),
    "flycast": (
        "Flycast",
        ["flycast"],
        "org.flycast.Flycast",
        ["{rom}"],
        [],
        "Dreamcast",
    ),
}
# Only IDs with confirmed, stable mappings are offered by the installer.
INSTALLABLE = {
    "mgba",
    "melonds",
    "azahar",
    "dolphin",
    "cemu",
    "duckstation",
    "pcsx2",
    "ppsspp",
    "rpcs3",
}


def candidates(path):
    ext = Path(path).suffix.lower()
    return [k for k, (_, _, a, b) in SYSTEMS.items() if ext in a + b]


def flatpak_environment(root):
    import os

    env = dict(os.environ)
    if root:
        env["FLATPAK_USER_DIR"] = str(root / "engines/flatpak")
    return env


def flatpaks(root=None):
    if root and not (root / "engines/flatpak").is_dir():
        return set()
    if not shutil.which("flatpak"):
        return set()
    try:
        return set(
            subprocess.check_output(
                [
                    "flatpak",
                    "list",
                    *(["--user"] if root else []),
                    "--app",
                    "--columns=application",
                ],
                env=flatpak_environment(root),
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=8,
            ).split()
        )
    except (OSError, subprocess.SubprocessError):
        return set()


def resolve(key, overrides, installed, private=()):
    name, bins, fp, args, mac, note = ENGINES[key]
    if key in overrides:
        p = Path(overrides[key]).expanduser()
        if p.is_file() and __import__("os").access(p, __import__("os").X_OK):
            return [str(p)], "custom"
        return None, "Invalid custom executable"
    if fp and fp in private:
        return ["flatpak", "run", "--user", fp], "private"
    for binary in bins:
        found = shutil.which(binary)
        if found:
            return [found], "native"
    if sys.platform == "darwin":
        for rel in mac:
            for root in [Path("/Applications"), Path.home() / "Applications"]:
                p = root / rel
                if p.is_file():
                    return [str(p)], "native"
    if fp and fp in installed:
        return ["flatpak", "run", fp], "flatpak"
    return None, "Not installed"


def launch_command(
    key, rom, overrides, installed, root=None, private=(), isolated=False, switch2_image=None
):
    cmd, mode = resolve(key, overrides, installed, private)
    if key == "switch2":
        if Path(rom).suffix.lower() != ".nup":
            raise ValueError("Switch 2 playback requires a complete .nup game.")
        if switch2_image and key not in overrides:
            cmd, mode = [str(switch2_image), "--appimage-extract-and-run"], "native"
    if not cmd:
        raise ValueError(f"{ENGINES[key][0]}: {mode}. Open Engines to set it up.")
    p = Path(rom).resolve()
    if not p.is_file():
        raise ValueError(
            "Game file is missing. Import it again from its current location."
        )
    if mode in ("private", "flatpak"):
        from platforms import game_files

        flags = [
            "--nofilesystem=host:reset",
            "--unshare=network",
            "--unshare=ipc",
            "--nosocket=session-bus",
            "--nosocket=system-bus",
            "--nosocket=ssh-auth",
            "--nosocket=gpg-agent",
            "--nosocket=pcsc",
            "--no-talk-name=org.freedesktop.Flatpak",
            "--no-talk-name=org.freedesktop.secrets",
            "--nodevice=all",
            "--device=dri",
            "--device=input",
        ]
        for item in game_files(p):
            if ":" in str(item) or ";" in str(item):
                raise ValueError("Rename this file to remove colons or semicolons.")
            flags.append(f"--filesystem={item}:ro")
    if mode == "private" or (mode == "flatpak" and isolated):
        profile = root / "engines/profiles" / cmd[-1]
        if profile.resolve() != profile or any(
            (profile / name).is_symlink() for name in ("config", "data", "cache")
        ):
            raise ValueError("Unsafe emulator profile path.")
        for name in ("config", "data", "cache"):
            (profile / name).mkdir(parents=True, exist_ok=True)
        flags.append(f"--filesystem={profile}")
        if isolated:
            flags.extend(
                [f"--env=HOME={profile}", f"--env=XDG_STATE_HOME={profile}/state"]
            )
        flags += [
            f"--env=XDG_{name.upper()}_HOME={profile / name}"
            for name in ("config", "data", "cache")
        ]
        cmd[-1:-1] = flags
    elif mode == "flatpak":
        cmd[-1:-1] = flags
    if isolated and key == "dolphin" and mode != "custom":
        home = (
            root
            / "engines/profiles"
            / (ENGINES[key][2] if mode in ("flatpak", "private") else key)
        )
        cmd += ["-u", str(home / "dolphin")]
    return cmd + [x.replace("{rom}", str(p)) for x in ENGINES[key][3]], mode


from platforms import extend, probe

extend(SYSTEMS, ENGINES)


def detect(path):
    p = Path(path)
    return probe(p, candidates(p), SYSTEMS)


ENGINES["switch2"] = (
    "Eglantine", [], None, ["-f", "-g", "{rom}"], [],
    "Switch 2 · experimental · complete .nup · Vulkan · installs automatically",
)
ENGINES["switch"] = (
    "Eden",
    ["eden"],
    "dev.eden_emu.eden",
    ["-f", "-g", "{rom}"],
    [],
    "Switch 1 · community Flatpak, unverified by Eden · requires your keys and firmware",
)
ENGINES["xbox"] = (
    "xemu",
    ["xemu"],
    "app.xemu.xemu",
    ["-full-screen", "-dvd_path", "{rom}"],
    [],
    "Original Xbox · BIOS, MCPX and HDD required",
)
ENGINES["shadps4"] = (
    "shadPS4",
    ["shadps4"],
    "net.shadps4.shadPS4",
    ["-g", "{rom}"],
    [],
    "PS4 · experimental · installed game required",
)
DEFAULTS = (
    "flycast",
    "mgba",
    "snes9x",
    "mupen",
    "melonds",
    "azahar",
    "dolphin",
    "cemu",
    "duckstation",
    "pcsx2",
    "ppsspp",
    "rpcs3",
    "xbox",
    "shadps4",
    "switch",
)
INSTALLABLE.update(DEFAULTS)
INSTALLABLE.update(("flycast", "snes9x"))


# Steam stays the authority for licenses, compatibility tools and cloud saves.
def steam_vdf(path):
    import re

    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 << 20:
            return {}
        data = path.read_text(encoding="utf-8-sig", errors="replace")
        result = {}
        stack = [result]
        key = None
        for match in re.finditer(r'//[^\n]*|"((?:[^"\\]|\\.)*)"|[{}]', data):
            tok = match[0]
            if tok.startswith("//"):
                continue
            if tok == "{":
                if key is None or len(stack) > 32:
                    return {}
                sub = {}
                stack[-1][key] = sub
                stack.append(sub)
                key = None
            elif tok == "}":
                if len(stack) == 1 or key is not None:
                    return {}
                stack.pop()
            else:
                value = re.sub(r'\\(["\\])', r"\1", match[1])
                if key is None:
                    key = value.lower()
                else:
                    stack[-1][key] = value
                    key = None
        return result if len(stack) == 1 else {}
    except (ValueError, OSError):
        return {}


def steam_client():
    import re

    home = Path.home()
    for folder, client in (
        (".local/share/Steam", "native"),
        (".steam/steam", "native"),
        (".var/app/com.valvesoftware.Steam/.local/share/Steam", "flatpak"),
        ("snap/steam/common/.local/share/Steam", "snap"),
    ):
        root = (home / folder).resolve()
        users = steam_vdf(root / "config/loginusers.vdf").get("users", {})
        if not isinstance(users, dict):
            continue
        for uid, user in users.items():
            if (
                re.fullmatch("[0-9]{17}", uid)
                and isinstance(user, dict)
                and (user.get("mostrecent") == "1" or len(users) == 1)
            ):
                return root, dict(
                    id=uid,
                    name=str(user.get("personaname") or "Steam player")[:64],
                    client=client,
                )
    return None, None


def steam_installs(root):
    import re

    paths = {root}
    libraries = steam_vdf(root / "steamapps/libraryfolders.vdf").get(
        "libraryfolders", {}
    )
    if isinstance(libraries, dict):
        for key, entry in libraries.items():
            path = entry.get("path") if isinstance(entry, dict) else entry
            if key.isdigit() and isinstance(path, str) and Path(path).is_absolute():
                paths.add(Path(path))
    found = {}
    for path in paths:
        for file in (path / "steamapps").glob("appmanifest_*.acf"):
            app = steam_vdf(file).get("appstate")
            if not isinstance(app, dict):
                continue
            aid = app.get("appid")
            name = app.get("name")
            if (
                not isinstance(aid, str)
                or not re.fullmatch("[1-9][0-9]{0,9}", aid)
                or file.name != "appmanifest_" + aid + ".acf"
                or not isinstance(name, str)
                or not name.strip()
            ):
                continue
            if name.startswith(
                (
                    "Steam Linux Runtime",
                    "Proton ",
                    "Steamworks Common Redistributables",
                    "Steamworks SDK",
                )
            ):
                continue
            try:
                if not int(app.get("stateflags", "4")) & 4:
                    continue
                size = max(0, int(app.get("sizeondisk", 0)))
                played = int(app.get("lastplayed", 0))
            except (TypeError, ValueError):
                continue
            found[aid] = dict(
                name=name[:200], size=size, installed=True, last_played=played
            )
    return found


def steam_owned(uid, key):
    import http.client, json, re

    if not re.fullmatch("[0-9a-fA-F]{32}", key) or not re.fullmatch("[0-9]{17}", uid):
        raise ValueError("Check your Steam Web API key.")
    # Never forward a key to another origin or save it in the library.
    conn = http.client.HTTPSConnection("api.steampowered.com", timeout=15)
    try:
        conn.request(
            "GET",
            f"/IPlayerService/GetOwnedGames/v1/?key={key}&steamid={uid}&include_appinfo=1&include_played_free_games=1",
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        games = json.loads(response.read(16 << 20))["response"]["games"]
        return {
            str(g["appid"]): dict(
                name=g["name"][:200],
                seconds=max(0, int(g.get("playtime_forever", 0))) * 60,
                installed=False,
                size=0,
                last_played=0,
            )
            for g in games
            if isinstance(g.get("name"), str)
            and re.fullmatch("[1-9][0-9]{0,9}", str(g.get("appid")))
        }
    except (
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        OSError,
        http.client.HTTPException,
    ):
        raise ValueError(
            "Steam could not share your games. Check your API key, connection and game privacy."
        ) from None
    finally:
        conn.close()


def steam_open(client, aid, action):
    import re

    if action not in ("run", "install", "uninstall") or not re.fullmatch(
        "[1-9][0-9]{0,9}", aid
    ):
        raise ValueError("Invalid Steam action.")
    cmd = {
        "native": ["steam"],
        "flatpak": ["flatpak", "run", "com.valvesoftware.Steam"],
        "snap": ["snap", "run", "steam"],
    }[client]
    if not shutil.which(cmd[0]):
        raise ValueError("Install and sign into Steam first.")
    subprocess.Popen(
        [*cmd, f"steam://{action}/{aid}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def steam_art(root, aid):
    cache = root / "appcache/librarycache"
    for image in [
        cache / (aid + "_library_600x900.jpg"),
        cache / aid / "library_600x900.jpg",
        *list((cache / aid).glob("*/library_600x900.jpg"))[:8],
    ]:
        if (
            image.is_file()
            and image.resolve() == image
            and image.stat().st_size <= 5 << 20
        ):
            return image.read_bytes()
