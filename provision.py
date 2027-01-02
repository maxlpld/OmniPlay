"""Install the curated console set without launching a software center."""

import base64, configparser, hashlib, os, shutil, subprocess, threading, urllib.request, tempfile
from pathlib import Path
from engines import (
    DEFAULTS,
    INSTALLABLE,
    ENGINES,
    resolve,
    flatpaks,
    flatpak_environment,
)

URL = "https://dl.flathub.org/repo/"
KEY = "8bdc20abc4e19c0796460beb5bfe0e7aa4138716999e19c6f2dbdd78cc41aeaa"


def checked_key(content):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(content)
    repo = cfg["Flatpak Repo"]
    key = base64.b64decode(repo["GPGKey"], validate=True)
    if repo["Url"] != URL or hashlib.sha256(key).hexdigest() != KEY:
        raise ValueError("Flathub signing key or URL changed. Setup stopped.")
    return key


def remote(log, root=None):
    with urllib.request.urlopen(
        "https://flathub.org/repo/flathub.flatpakrepo", timeout=30
    ) as f:
        key = checked_key(f.read(65536).decode())
    with tempfile.NamedTemporaryFile() as tmp:
        tmp.write(key)
        tmp.flush()
        run(
            [
                "remote-add",
                "--if-not-exists",
                "--gpg-import=" + tmp.name,
                "omniplay-flathub",
                URL,
            ],
            log,
            90,
            root=root,
        )
        run(
            [
                "remote-modify",
                "--gpg-verify",
                "--url=" + URL,
                "--gpg-import=" + tmp.name,
                "omniplay-flathub",
            ],
            log,
            90,
            root=root,
        )


def run(args, log, timeout=3600, root=None):
    subprocess.run(
        ["flatpak", "--user", *args],
        check=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        env={**flatpak_environment(root), "LC_ALL": "C"},
    )


class Provision:
    def __init__(self, path, overrides):
        self.path = path
        self.overrides = overrides
        self.info = None
        self.marker = path / "setup-v4"

    def busy(self):
        return bool(self.info and self.info["running"])

    def start(self, key):
        if self.busy():
            raise ValueError("Setup is already running.")
        if key != "defaults" and key not in INSTALLABLE:
            raise ValueError("No approved package for this engine.")
        self.info = dict(
            running=True, engine="Checking consoles", percent=0, code=None, failed=[]
        )
        threading.Thread(target=self.worker, args=(key,), daemon=True).start()

    def copy_legacy_profile(self, app):
        source = Path.home() / ".var/app" / app
        destination = self.path / "engines/profiles" / app
        if source.is_dir() and not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
                profile = Path(tmp) / "profile"
                for name in ("config", "data"):
                    if (source / name).is_dir():
                        shutil.copytree(source / name, profile / name, symlinks=True)
                if profile.is_dir():
                    profile.rename(destination)

    def worker(self, key):
        keys = DEFAULTS if key == "defaults" else (key,)
        failures = []
        try:
            with (self.path / "install.log").open("w", buffering=1) as log:
                installed = flatpaks(self.path)
                pending = [
                    k
                    for k in keys
                    if ENGINES[k][2] not in installed and k not in self.overrides
                ]
                if pending:
                    if not shutil.which("flatpak"):
                        raise ValueError("Flatpak missing. Run the Linux installer.")
                    self.info["engine"] = "Verifying Flathub"
                    remote(log, self.path)
                for n, k in enumerate(pending):
                    name, _, app, *_ = ENGINES[k]
                    self.info.update(
                        engine=f"{name} · {n+1} of {len(pending)}",
                        percent=int(100 * n / len(pending)),
                    )
                    if getattr(self, "terminal", False):
                        print(self.info["engine"], flush=True)
                    print("Installing", app, file=log)
                    try:
                        run(
                            [
                                "install",
                                "--noninteractive",
                                "-y",
                                "--app",
                                "omniplay-flathub",
                                app + "//stable",
                            ],
                            log,
                            root=self.path,
                        )
                        if app not in flatpaks(self.path):
                            raise ValueError("Package missing after installation")
                        self.copy_legacy_profile(app)
                    except Exception as e:
                        failures.append(name)
                        print(name, str(e), file=log)
                if key == "defaults" and not failures:
                    self.marker.touch()
        except Exception as e:
            failures.append("Setup")
            with (self.path / "install.log").open("a") as log:
                print(str(e), file=log)
        self.info.update(
            engine=(
                "Needs attention · " + ", ".join(failures)
                if failures
                else "Setup complete"
            ),
            percent=100,
            code=int(bool(failures)),
            failed=failures,
            running=False,
        )


def setup(root):
    """Run synchronously so first launch does not compete with provisioning."""
    import time
    task = Provision(root, {})
    task.terminal = True
    task.info = {}
    task.worker("defaults")
    if task.info["failed"]:
        print("Retrying missing packages once…", flush=True)
        time.sleep(3)
        task.worker("defaults")
    print(task.info["engine"], flush=True)
    if task.info["failed"]:
        print("Available systems still work. Missing packages retry automatically on launch.")


def smoke():
    """Run the included game without connecting a display or using player saves."""
    from devices import confined_player
    from managed import locate
    root = Path.home() / ".local/share/omniplay"
    game = Path(__file__).resolve().parent / "extras/Beacon.gba"
    installed = locate("gba", root)
    if not installed:
        raise SystemExit("The GBA engine did not install correctly.")
    exe, core = installed
    with tempfile.TemporaryDirectory(dir=root) as work:
        session = Path(work)
        for sub in ("states", "saves"):
            (session / sub).mkdir()
        cfg = session / "test.cfg"
        cfg.write_text(
            'video_driver = "null"\naudio_driver = "null"\ninput_driver = "null"\n'
            'input_joypad_driver = "null"\nconfig_save_on_exit = "false"\n'
            'menu_start_screen = "false"\nsavestate_auto_save = "true"\n'
            'sort_savestates_enable = "false"\n'
            f'savestate_directory = "{session}/states"\nsavefile_directory = "{session}/saves"\n'
        )
        cmd = [exe, "-v", "-c", str(cfg), "--max-frames=120", "-L", core, str(game)]
        with confined_player(cmd, None, {}, root, [game], session, "retroarch") as (launch, opts):
            with (root / "playback-test.log").open("w") as log:
                result = subprocess.run(launch, **opts, timeout=60, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT)
        if result.returncode or not any(p.stat().st_size for p in (session / "states").rglob("*.auto")):
            raise SystemExit("Beacon playback check failed. See " + str(root / "playback-test.log"))


if __name__ == "__main__":
    setup(Path.home() / ".local/share/omniplay")


# Release builds embed this payload so older, fixed-file updaters also receive it.
OPENBIOS_DATA = b""
OPENBIOS_SHA256 = "930eacd7526c93919f0f65c190b38d5447b79122b774b2a857edff735b599f09"


def openbios():
    import zlib
    data = (zlib.decompress(base64.b64decode(OPENBIOS_DATA, validate=True))
            if OPENBIOS_DATA else (Path(__file__).parent / "bios/openbios.bin").read_bytes())
    if len(data) != 524288 or hashlib.sha256(data).hexdigest() != OPENBIOS_SHA256:
        raise ValueError("OpenBIOS integrity check failed.")
    return data


def verify_openbios():
    import downloads
    with tempfile.TemporaryDirectory() as work:
        image = Path(work) / "openbios.bin"
        image.write_bytes(openbios())
        warning = downloads.scan(image, {})
        if warning:
            raise ValueError("OpenBIOS blocked · " + warning)


def prepare_bios(key, mode, base, library, job):
    """Populate only the selected sandbox. Never overwrite the owner's BIOS."""
    import downloads
    ps1 = key == "duckstation"
    kind = "PS1" if ps1 else "PS2"
    app = ENGINES[key][2]
    sub = Path("data/duckstation/bios" if ps1 else "config/PCSX2/bios")
    profiles = Path("engines/profiles")
    target = base / profiles / (key if mode == "native" else app) / sub
    if target.resolve() != target:
        raise ValueError("Unsafe BIOS path.")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    sizes = {524288} if ps1 else {4 << 20, 8 << 20}
    home = Path.home()

    def candidates(folder):
        if folder.is_dir() and folder.resolve() == folder:
            for p in sorted(folder.iterdir()):
                if (p.suffix.lower() in (".bin", ".rom", ".bios") and not p.is_symlink()
                        and p.is_file() and p.stat().st_size in sizes):
                    yield p

    def check(p):
        warning = downloads.scan(p, job)
        if warning:
            raise ValueError(kind + " BIOS blocked · " + warning)

    existing = list(candidates(target))
    if existing:
        for p in existing:
            check(p)
        return
    sources = [
        home / "Games/OmniPlay/BIOS" / kind,
        library / profiles / app / sub,
        library / profiles / key / sub,
        home / ".var/app" / app / sub,
        home / (".local/share/duckstation/bios" if ps1 else ".config/PCSX2/bios"),
    ]
    source = next((p for folder in sources for p in candidates(folder)), None)
    if not source and not ps1:
        raise ValueError("PS2 needs your own BIOS. Put it in ~/Games/OmniPlay/BIOS/PS2 and press Play again.")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        staged = Path(tmp) / "bios.bin"
        if source:
            with source.open("rb") as f:
                data = f.read(max(sizes) + 1)
            if len(data) not in sizes:
                raise ValueError("BIOS file changed.")
        else:
            data = openbios()
        staged.write_bytes(data)
        check(staged)
        os.link(staged, target / (source.name if source else "openbios.bin"))
