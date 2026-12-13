"""Native RetroArch integration. Keep saves independent of the launcher database."""

from pathlib import Path
import os, shutil, hashlib, sysconfig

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


def locate(system):
    exe = shutil.which("retroarch")
    if not exe:
        return
    dirs = [
        Path("/usr/lib") / (sysconfig.get_config_var("MULTIARCH") or "") / "libretro",
        Path("/usr/lib/libretro"),
        Path("/usr/lib64/libretro"),
        Path("/usr/local/lib/libretro"),
        Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "retroarch/cores",
    ]
    if os.getenv("OMNIPLAY_CORES"):
        dirs.insert(0, Path(os.environ["OMNIPLAY_CORES"]))
    for name in CORES.get(system, "").split():
        for d in dirs:
            f = d / (name + "_libretro.so")
            if f.is_file():
                return [exe, str(f)]


def folder(root, g):
    key = hashlib.sha256((g["system"] + "\0" + g["path"]).encode()).hexdigest()[:24]
    return root / "sessions" / key


def checkpoint(root, g):
    p = folder(root, g) / "states" / (Path(g["path"]).stem + ".state.auto")
    try:
        return p.stat().st_mtime_ns if p.stat().st_size else 0
    except OSError:
        return 0


def plan(root, g, profile, cold=False):
    exe, core = locate(g["system"]) or (None, None)
    if not core:
        raise ValueError("Install native RetroArch and a compatible core first.")
    if g.get("core") and Path(core).name != g["core"]:
        raise ValueError(
            "Restore the original core " + g["core"] + " to protect your saves."
        )
    base = folder(root, g)
    if any(c in str(base) for c in '"\n\r|'):
        raise ValueError("Unsupported configuration path.")
    for d in ["states", "saves"]:
        (base / d).mkdir(parents=True, exist_ok=True)
    state = base / "states" / (Path(g["path"]).stem + ".state.auto")
    if checkpoint(root, g):
        tmp = base / "previous.tmp"
        shutil.copyfile(state, tmp)
        tmp.replace(base / "previous.auto")
    settings = dict(
        config_save_on_exit=False,
        video_fullscreen=True,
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
    cfg = base / "session.cfg"
    cfg.write_text(
        "".join(
            f'{k} = "{str(v).lower() if isinstance(v,bool) else v}"\n'
            for k, v in settings.items()
        )
    )
    return [exe, "-v", "-f", "--appendconfig=" + str(cfg), "-L", core, g["path"]]
