"""Native RetroArch integration. Keep saves independent of the launcher database."""

from pathlib import Path
import os, shutil, hashlib, sysconfig, mmap, tempfile, subprocess

CORES = dict(
    gb="mgba",
    gbc="mgba",
    gba="mgba",
    nes="nestopia fceumm",
    snes="snes9x bsnes_mercury_balanced",
    genesis="genesis_plus_gx picodrive",
    sms="genesis_plus_gx picodrive",
    gg="genesis_plus_gx picodrive",
    a2600="stella",
    pce="mednafen_pce_fast",
    lynx="handy",
    nds="melondsds melonds desmume",
    n64="mupen64plus_next",
    ps1="swanstation pcsx_rearmed mednafen_psx_hw",
)


def locate(system, root=None):
    exe = shutil.which("retroarch")
    dirs = [
        Path("/usr/lib") / (sysconfig.get_config_var("MULTIARCH") or "") / "libretro",
        Path("/usr/lib/libretro"),
        Path("/usr/lib64/libretro"),
        Path("/usr/local/lib/libretro"),
        Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "retroarch/cores",
    ]
    if root:
        private = root / "engines/native"
        private_exe = private / "usr/bin/retroarch"
        if private_exe.is_file():
            exe = str(private_exe)
            dirs[:0] = sorted((private / "usr/lib").glob("*/libretro"))
    if not exe:
        return
    if os.getenv("OMNIPLAY_CORES"):
        dirs.insert(0, Path(os.environ["OMNIPLAY_CORES"]))
    for name in CORES.get(system, "").split():
        for d in dirs:
            f = d / (name + "_libretro.so")
            if f.is_file():
                return [exe, str(f)]


def folder(root, g, player="owner"):
    import re

    original = g.get("source", g["path"])
    key = (
        g.get("save_key")
        or hashlib.sha256((g["system"] + "\0" + original).encode()).hexdigest()[:24]
    )
    if not re.fullmatch("[0-9a-f]{24}", key) or (
        player != "owner" and not re.fullmatch("[0-9a-f]{32}", player)
    ):
        raise ValueError("Invalid save location.")
    base = root if player == "owner" else root / "players" / player
    path = base / "sessions" / key
    if path.resolve() != path.absolute():
        raise ValueError("Invalid save directory.")
    return path


def checkpoint(root, g, player="owner"):
    p = folder(root, g, player) / "states" / (Path(g["path"]).stem + ".state.auto")
    try:
        return p.stat().st_mtime_ns if p.stat().st_size else 0
    except OSError:
        return 0


def plan(
    root,
    g,
    profile,
    cold=False,
    fullscreen=True,
    *,
    prefs=None,
    embedded=False,
    player="owner",
):
    prefs = preferences(prefs)
    exe, core = locate(g["system"], root) or (None, None)
    if not core:
        raise ValueError("Install native RetroArch and a compatible core first.")
    if g.get("core") and Path(core).name != g["core"]:
        raise ValueError(
            "Restore the original core " + g["core"] + " to protect your saves."
        )
    base = folder(root, g, player)
    if any(c in str(base) for c in '"\n\r|'):
        raise ValueError("Unsupported configuration path.")
    for d in ["states", "saves"]:
        (base / d).mkdir(parents=True, exist_ok=True)
    state = base / "states" / (Path(g["path"]).stem + ".state.auto")
    if checkpoint(root, g, player):
        tmp = base / "previous.tmp"
        shutil.copyfile(state, tmp)
        tmp.replace(base / "previous.auto")
    settings = dict(
        config_save_on_exit=False,
        video_fullscreen=fullscreen,
        video_font_enable=False,
        video_msg_bgcolor_enable=False,
        menu_start_screen=False,
        menu_enable_widgets=False,
        notification_show_autoconfig=False,
        input_overlay_enable=False,
        input_auto_mouse_grab=False,
        auto_overrides_enable=False,
        input_player1_up="up",
        input_player1_down="down",
        input_player1_left="left",
        input_player1_right="right",
        input_player1_a="x",
        input_player1_b="z",
        input_player1_x="s",
        input_player1_y="a",
        input_player1_l="q",
        input_player1_r="w",
        input_player1_start="enter",
        input_player1_select="rshift",
        input_menu_toggle="f1",
        input_enable_hotkey="nul",
        input_exit_emulator="escape",
        input_player1_r_x_minus="j",
        input_player1_r_x_plus="l",
        input_player1_r_y_minus="i",
        input_player1_r_y_plus="k",
        input_player1_r2="space",
        video_windowed_fullscreen=True,
        video_smooth=profile == "soft",
        video_scale_integer=profile == "pixel",
        video_force_aspect=True,
        video_vsync=True,
        menu_pause_libretro=True,
        input_menu_toggle_gamepad_combo=4,
        input_quit_gamepad_combo=3,
        quit_press_twice=False,
        autosave_interval=10,
        savestate_auto_save=True,
        savestate_auto_load=not cold,
        core_info_savestate_bypass=True,
        sort_savestates_enable=False,
        sort_savefiles_enable=False,
        sort_savestates_by_content_enable=False,
        sort_savefiles_by_content_enable=False,
        savestates_in_content_dir=False,
        savefiles_in_content_dir=False,
        savefile_directory=base / "saves",
        savestate_directory=base / "states",
    )
    private = root / "engines/native/usr/share"
    if private.is_dir():
        preferred_bios = root / "engines/profiles/retroarch/system"
        legacy_bios = (
            Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "retroarch/system"
        )
        if legacy_bios.is_dir() and not preferred_bios.is_dir():
            settings["system_directory"] = legacy_bios
        else:
            preferred_bios.mkdir(parents=True, exist_ok=True)
            settings["system_directory"] = preferred_bios
        for key, candidates in {
            "assets_directory": ["libretro/assets", "retroarch/assets"],
            "libretro_info_path": ["libretro/info"],
            "joypad_autoconfig_dir": ["libretro/autoconfig"],
        }.items():
            for relative in candidates:
                if (private / relative).is_dir():
                    settings[key] = private / relative
                    break
    if embedded:
        settings.update(
            load_dummy_on_core_shutdown=False,
            quit_on_close_content=1,
            video_driver="null",
            input_driver="null",
            input_joypad_driver="null",
            pause_nonactive=False,
            video_fullscreen=False,
            video_threaded=False,
            input_menu_toggle_gamepad_combo=0,
            input_quit_gamepad_combo=0,
            audio_sync=True,
            audio_rate_control=True,
            audio_out_rate=48000,
            audio_latency=prefs["buffer"],
            audio_enable=True,
            video_refresh_rate=60,
            audio_max_timing_skew=0.0,
            video_vsync=False,
            run_ahead_enabled=False,
            rewind_enable=False,
            network_cmd_enable=False,
            stdin_cmd_enable=False,
            auto_remaps_enable=False,
        )
    if Path(core).name == "desmume_libretro.so":
        options = base / "core-options.cfg"

        values = dict(
            desmume_pointer_type="touch",
            desmume_pointer_device="r-stick",
            desmume_pointer_device_r="emulated",
            desmume_cpu_mode=prefs["cpu"],
            desmume_num_cores="2" if (os.cpu_count() or 1) >= 4 else "1",
            desmume_internal_resolution="256x192",
            desmume_frameskip="0",
        )
        if embedded:
            values.update(desmume_screens_layout="top/bottom", desmume_screens_gap="0")
        text = options.read_text() if options.is_file() else ""
        if embedded:
            options = base / "integrated.cfg"
        lines = [
            line
            for line in text.splitlines()
            if line.split("=", 1)[0].strip() not in values
        ]
        lines.extend(f'{k} = "{v}"' for k, v in values.items())
        options.write_text("\n".join(lines) + "\n")
        settings["core_options_path"] = options
        # Prevent a previous DeSmuME.opt from shadowing the per-session file.
        settings["global_core_options"] = True
        settings["game_specific_options"] = False
    cfg = base / "session.cfg"
    cfg.write_text(
        "".join(
            f'{k} = "{str(v).lower() if isinstance(v,bool) else v}"\n'
            for k, v in settings.items()
        )
    )
    return [
        exe,
        "-v",
        *(["-f"] if fullscreen else []),
        "--appendconfig=" + str(cfg),
        "-L",
        core,
        g["path"],
    ]


SOFTWARE = {
    "mgba",
    "desmume",
    "nestopia",
    "snes9x",
    "genesis_plus_gx",
    "picodrive",
    "fceumm",
    "stella",
    "handy",
    "mednafen_pce_fast",
}
CONTROLS = dict(
    b="Z",
    y="A",
    select="SHIFT",
    start="ENTER",
    up="UP",
    down="DOWN",
    left="LEFT",
    right="RIGHT",
    a="X",
    x="S",
    l="Q",
    r="W",
    l2="E",
    r2="SPACE",
    l3="R",
    r3="T",
    pen_up="I",
    pen_down="K",
    pen_left="J",
    pen_right="L",
)
ALLOWED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") | {
    "UP",
    "DOWN",
    "LEFT",
    "RIGHT",
    "ENTER",
    "SHIFT",
    "SPACE",
    "CTRL",
    "BACKSPACE",
    "TAB",
    ",",
    ".",
    "/",
    ";",
    "'",
    "[",
    "]",
    "-",
    "=",
    "\\",
    "<",
    "Ö",
    "Ä",
    "Ü",
    "É",
    "È",
    "À",
    "Ç",
}
DEFAULTS = {
    "keys": CONTROLS,
    "hud": "off",
    "stats": "fps",
    "buffer": 80,
    "cpu": "jit",
    "volume": 100,
    "embedded": True,
}


def preferences(data=None):
    if data is not None and not isinstance(data, dict):
        raise ValueError("Invalid preferences.")
    p = {**DEFAULTS, **(data or {})}
    keys = p["keys"]
    if (
        not isinstance(keys, dict)
        or keys.keys() != CONTROLS.keys()
        or any(not isinstance(v, str) or v not in ALLOWED for v in keys.values())
        or len(set(keys.values())) != len(keys)
    ):
        raise ValueError("Choose distinct keys for each control.")
    if (
        p["hud"] not in ("off", "tl", "tr", "bl", "br")
        or p["stats"] not in ("fps", "full")
        or p["buffer"] not in (48, 64, 80, 96, 128)
        or p["cpu"] not in ("jit", "interpreter")
        or type(p["volume"]) is not int
        or not 0 <= p["volume"] <= 100
        or type(p["embedded"]) is not bool
    ):
        raise ValueError("Invalid playback settings.")
    return {k: p[k] for k in DEFAULTS}


# The game runs in RetroArch's process. Forward the libretro ABI to the
# original core. Shared memory holds only the latest frame and input snapshot.
# Release builds carry the Linux adapter here so the fixed list of files
# in earlier updaters also delivers it. Source checkouts compile bridge.c.
BUNDLED_BRIDGE = b""


def compile_bridge(output):
    subprocess.run(
        [
            "cc",
            "-O2",
            "-std=gnu11",
            "-shared",
            "-fPIC",
            "-Wl,-z,relro,-z,now",
            "-o",
            str(output),
            str(Path(__file__).with_name("bridge.c")),
            "-ldl",
        ],
        check=True,
        timeout=30,
    )


def bridge_path(root, build=True):
    import base64

    binary = base64.b64decode(BUNDLED_BRIDGE, validate=True)
    digest = hashlib.sha256(
        binary or Path(__file__).with_name("bridge.c").read_bytes()
    ).hexdigest()[:16]
    target = root / "engines/native" / ("omnis-" + digest + "_libretro.so")
    if not build:
        return target
    if target.is_file() and (not binary or target.read_bytes() == binary):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        output = Path(temp) / target.name
        if binary:
            output.write_bytes(binary)
        else:
            compile_bridge(output)
        output.replace(target)
    return target


class Surface:
    def __init__(self, path, cmd, prefs):
        core = cmd[-2]
        cmd[-2] = str(bridge_path(path))
        self.fd = os.memfd_create("omnis-frame")
        try:
            os.ftruncate(self.fd, 4096 + 16777216)
            self.memory = mmap.mmap(self.fd, 0)
        except Exception:
            os.close(self.fd)
            raise
        self.env = {"OMNIS_CORE": core, "OMNIS_FRAME": str(self.fd)}
        self.words = memoryview(self.memory).cast("I")
        self.words[7] = prefs["volume"]
        self.paused = False
        self.closing = False

    def close(self):
        if self.fd < 0:
            return
        os.close(self.fd)
        self.fd = -1
        self.words.release()
        self.memory.close()

    def __del__(self):
        if hasattr(self, "words"):
            self.close()
