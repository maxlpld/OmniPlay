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

    personal = vault(library, kind.lower(), kind.lower() + ".bin")
    if personal.exists():
        validate_system(personal, personal.name)
        check(personal)
        place(personal, target / "omnis.bin")
        if ps1:
            fallback = safe(target / "openbios.bin")
            if fallback.is_file() and fallback.stat().st_size == 524288 and file_digest(fallback) == OPENBIOS_SHA256:
                fallback.unlink()
        for other in candidates(target):
            if other.name != "omnis.bin":
                check(other)
        return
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
        raise ValueError("PS2 needs your own BIOS. Choose a 4 or 8 MiB BIOS file.")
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


# Each filename below is controlled by the app, never by an archive member.
SYSTEM_FILES = {
    "ps1": {"ps1.bin": "Optional personal BIOS · 512 KiB · .bin, .rom or .bios"},
    "ps2": {"ps2.bin": "PS2 BIOS · 4 or 8 MiB · .bin, .rom or .bios"},
    "ps3": {"PS3UPDAT.PUP": "PS3 system update · PS3UPDAT.PUP"},
    "xbox": {"mcpx.bin": "MCPX boot ROM · 512 bytes",
             "flash.bin": "Flash BIOS · 256 KiB, 512 KiB or 1 MiB",
             "disk.qcow2": "Xbox hard drive · standalone .qcow2 image"},
    "switch": {"prod.keys": "prod.keys",
               "firmware.zip": "Firmware · one ZIP containing .nca files",
               "title.keys": "title.keys · optional"},
}


def safe(path):
    if not path.is_absolute() or path.resolve() != path or path.is_symlink():
        raise ValueError("Choose a local file or folder without symbolic links.")
    return path


def vault(root, system, slot):
    if slot not in SYSTEM_FILES.get(system, {}):
        raise ValueError("Unknown system file.")
    return safe(root / "system-files" / system / slot)


def checklist(root):
    from engines import SYSTEMS
    result = {}
    for system, slots in SYSTEM_FILES.items():
        rows = []
        for slot, label in slots.items():
            present = vault(root, system, slot).is_file()
            rows.append(dict(slot=slot, label=label, present=present,
                             optional=slot in ("title.keys", "ps1.bin")))
        result[system] = dict(name=SYSTEMS[system][0], files=rows)
    return result


def validate_system(path, slot):
    n = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(104)
    sizes = {"ps1.bin": (524288,), "ps2.bin": (4 << 20, 8 << 20),
             "mcpx.bin": (512,), "flash.bin": (262144, 524288, 1048576)}
    if slot in sizes:
        valid = n in sizes[slot]
    elif slot == "PS3UPDAT.PUP":
        valid = 1 << 20 < n <= 1 << 30 and header.startswith(b"SCEUF\0\0\0")
    elif slot == "disk.qcow2":
        version = int.from_bytes(header[4:8], "big")
        valid = (n >= 512 and header[:4] == b"QFI\xfb" and version in (2, 3)
                 and not any(header[8:20]) and not any(header[32:36])
                 and (version == 2 or not (header[79] & 4)))
    elif slot == "firmware.zip":
        valid = n <= 1 << 30 and header.startswith(b"PK\x03\x04")
    else:
        valid = 0 < n <= 16 << 20 and b"\0" not in header
    if not valid:
        raise ValueError("Wrong size or format. Choose " + next(
            row[slot] for row in SYSTEM_FILES.values() if slot in row))


def scan_system(path, job):
    import downloads
    warning = downloads.scan(safe(path), job)
    if warning:
        raise ValueError("System file blocked · " + warning)


def unpack_firmware(source, target, job):
    import downloads, re
    # The untrusted ZIP parser runs only inside the existing worker sandbox.
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        bundle = Path(temp) / "contents"
        with bundle.open("xb") as out:
            code, error = downloads.worker(source, "firmware", out, 1 << 30)
        if code or error:
            raise ValueError("Choose a ZIP containing only exported .nca files (up to 1 GiB expanded).")
        scan_system(bundle, job)
        seen = set()
        with bundle.open("rb") as stream:
            while line := stream.readline(80):
                match = re.fullmatch(rb"([0-9a-f]{32}\.nca) ([0-9]{1,10})\n", line)
                if not match or match[1] in seen or len(seen) >= 1024:
                    raise ValueError("Invalid firmware index.")
                seen.add(match[1])
                remaining = int(match[2])
                if remaining < 1:
                    raise ValueError("Empty firmware file.")
                with (target / match[1].decode()).open("xb") as out:
                    while remaining:
                        block = stream.read(min(remaining, 1 << 20))
                        if not block:
                            raise ValueError("Incomplete firmware.")
                        out.write(block)
                        remaining -= len(block)
        if not seen:
            raise ValueError("No firmware found.")


def import_system(root, system, slot, source, job, copy):
    dest = vault(root, system, slot)
    source = safe(Path(source))
    if not source.is_file():
        raise ValueError("Choose a regular file.")
    if slot.endswith(".keys"):
        if source.name.lower() != slot:
            raise ValueError("Choose " + slot)
    elif source.suffix.lower() not in ((".bin", ".rom", ".bios") if slot.endswith(".bin")
                                      else (Path(slot).suffix.lower(),)):
        raise ValueError("Choose " + SYSTEM_FILES[system][slot])
    validate_system(source, slot)
    dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / slot
        copy(source, staged, job)
        staged.chmod(0o600)
        validate_system(staged, slot)
        scan_system(staged, job)
        if slot == "firmware.zip":
            unpack_firmware(staged, Path(temp), job)
        os.replace(staged, safe(dest))


def place(source, target):
    safe(target).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        shutil.copyfile(safe(source), staged)
        staged.chmod(0o600)
        os.replace(staged, safe(target))


def setup_console(system, mode, base, library, job, run):
    from engines import SYSTEMS
    import json
    key = SYSTEMS[system][1]
    home = safe(base / "engines/profiles" / (key if mode == "native" else ENGINES[key][2]))
    home.mkdir(parents=True, exist_ok=True, mode=0o700)

    def get(slot, optional=False):
        source = vault(library, system, slot)
        if source.is_file():
            validate_system(source, slot)
            scan_system(source, job)
            return source
        if not optional:
            raise ValueError("Console files needed · " + SYSTEM_FILES[system][slot])

    if system == "ps2":
        ini = safe(home / "config/PCSX2/inis/PCSX2.ini")
        if not ini.exists():
            job["message"] = "Setting up PCSX2…"
            run(None, ["-testconfig"])
        if not safe(ini).is_file() or ini.stat().st_size > 4 << 20:
            raise ValueError("PCSX2 could not create its configuration.")
        import re
        data = ini.read_text(encoding="utf-8-sig")
        def setting(section, name, value):
            nonlocal data
            header = re.search(r"(?m)^\[" + section + r"\][ \t]*$", data)
            if not header:
                data += f"\n[{section}]\n{name} = {value}\n"
                return
            rest = data[header.end():]
            end = rest.find("\n[")
            part = rest if end == -1 else rest[:end]
            part, count = re.subn(r"(?m)^" + name + r"\s*=.*$", name + " = " + value, part)
            if not count:
                part = "\n" + name + " = " + value + part
            data = data[:header.end()] + part + ("" if end == -1 else rest[end:])
        setting("UI", "SetupWizardIncomplete", "false")
        if vault(library, "ps2", "ps2.bin").exists():
            setting("Filenames", "BIOS", "omnis.bin")
            setting("Folders", "Bios", "bios")
        with tempfile.TemporaryDirectory(dir=ini.parent) as tmp:
            changed = Path(tmp) / "settings"
            changed.write_text(data)
            os.replace(changed, safe(ini))
    elif system == "ps3":
        def installed():
            return any(safe(home / sub / "rpcs3/dev_flash/vsh/module/vsh.self").is_file()
                       for sub in ("config", "data"))
        source = get("PS3UPDAT.PUP", installed())
        if not source:
            return
        marker = safe(home / ".omnis-pup")
        digest = file_digest(source)
        if installed() and marker.is_file() and marker.stat().st_size == 64 and marker.read_text() == digest:
            return
        job["message"] = "Installing PS3 firmware in this game profile…"
        run(source, ["--headless", "--installfw", str(source)])
        if not installed():
            raise ValueError("RPCS3 did not install the firmware. Check PS3UPDAT.PUP.")
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            stamp = Path(tmp) / "version"
            stamp.write_text(digest)
            os.replace(stamp, safe(marker))
    elif system == "xbox":
        folder = safe(home / "data/xemu/xemu")
        config = safe(folder / "xemu.toml")
        if config.is_file() and not any(vault(library, system, s).exists() for s in SYSTEM_FILES[system]):
            return
        paths = {}
        for field, slot in zip(("bootrom_path", "flashrom_path", "hdd_path"), SYSTEM_FILES[system]):
            target = safe(folder / slot)
            if field == "hdd_path" and target.exists():
                validate_system(target, slot)
                scan_system(target, job)
            else:
                place(get(slot), target)
            paths[field] = str(target)
        import re, tomllib
        if config.exists() and (not config.is_file() or config.stat().st_size > 4 << 20):
            raise ValueError("Invalid xemu configuration.")
        text = config.read_text() if config.exists() else ""
        section = re.search(r"(?m)^\[sys\.files\][ \t]*$", text)
        if not section:
            text += "\n[sys.files]\n"
            start = len(text)
        else:
            start = section.end()
        end = text.find("\n[", start)
        if end == -1:
            end = len(text)
        block = re.sub(r"(?m)^[ \t]*(bootrom_path|flashrom_path|hdd_path)[ \t]*=.*$", "", text[start:end])
        text = text[:start] + "\n" + "".join(
            field + " = " + json.dumps(path, ensure_ascii=False) + "\n"
            for field, path in paths.items()) + block.strip("\n") + text[end:]
        tomllib.loads(text)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            staged = Path(temp) / "xemu.toml"
            staged.write_text(text)
            os.replace(staged, safe(config))
    elif system == "switch":
        eden = safe(home / "data/eden")
        for slot in ("prod.keys", "title.keys"):
            dest = safe(eden / "keys" / slot)
            source = get(slot, slot == "title.keys" or dest.is_file())
            if source:
                place(source, dest)
            elif dest.is_file():
                scan_system(dest, job)
        directory = safe(eden / "nand/system/Contents/registered")
        source = get("firmware.zip", directory.is_dir() and any(directory.glob("*.nca")))
        if source:
            directory.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
                staged = Path(tmp) / "new"
                staged.mkdir()
                unpack_firmware(source, staged, job)
                backup = None
                if directory.exists():
                    if any(f.is_symlink() or not f.is_file() or f.suffix != ".nca" for f in directory.iterdir()):
                        raise ValueError("Existing Eden content requires review. No files replaced.")
                    # Keep an original, user-managed installation outside the swap.
                    if not safe(directory.parent / ".omnis-managed").exists() and any(directory.iterdir()):
                        backup = safe(directory.parent / "registered.before-omnis")
                        if backup.exists():
                            raise ValueError("Eden backup already exists. Existing files kept.")
                    else:
                        backup = Path(tmp) / "old"
                    os.rename(directory, backup)
                try:
                    os.rename(staged, directory)
                except OSError:
                    if backup:
                        os.rename(backup, directory)
                    raise
                marker = safe(directory.parent / ".omnis-managed")
                if not marker.exists():
                    marker.touch(exist_ok=False)


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# Upstream Linux x86-64 release asset. Never run the AppImage on the host.
EGLANTINE = "eglantine_v1.3.0_linux-x86_64.AppImage"
EGLANTINE_URL = "https://github.com/Eglantine-Community/Eglantine/releases/download/v1.3.0/" + EGLANTINE
EGLANTINE_SHA = "4e6ee9f99a52aaae824ffef6b5f4e3f52efd97ebd1f23238714b83fdfcc17f0f"


def switch2_path(root):
    return safe(root / "engines/switch2" / EGLANTINE)


def ensure_switch2(root, job):
    import downloads, platform
    if (platform.system() != "Linux" or platform.machine() != "x86_64"
            or tuple(map(int, os.confstr("CS_GNU_LIBC_VERSION").split()[-1].split("."))) < (2, 39)):
        raise ValueError("Switch 2 requires x86-64 Linux with glibc 2.39 or later.")
    target = switch2_path(root)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    def verify(path):
        job["message"] = "Scanning Eglantine…"
        # This is an approved executable. Game MIME and no-executable rules
        # stay in effect for all user content, including NUP files.
        warning = downloads._clam(path, job)
        if warning:
            raise ValueError("Switch 2 engine blocked · " + warning)
        if file_digest(path) != EGLANTINE_SHA:
            raise ValueError("Eglantine checksum mismatch. Playback blocked.")

    if target.is_file() and target.stat().st_size <= 160 << 20 and file_digest(target) == EGLANTINE_SHA:
        verify(target)
        return target
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        path = Path(temp) / EGLANTINE
        job["message"] = "Installing Switch 2 support…"
        try:
            with urllib.request.urlopen(EGLANTINE_URL, timeout=90) as response, path.open("xb") as out:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Insecure engine download.")
                while block := response.read(1 << 20):
                    if out.tell() + len(block) > 160 << 20:
                        raise ValueError("Unexpected engine download size.")
                    out.write(block)
                    job["message"] = f"Downloading Eglantine · {out.tell() >> 20} MiB"
        except OSError as exc:
            raise ValueError("Switch 2 download failed. Check your connection and press Play again.") from exc
        if file_digest(path) != EGLANTINE_SHA:
            raise ValueError("Eglantine checksum mismatch. Download discarded.")
        verify(path)
        path.chmod(0o500)
        os.replace(path, safe(target))
    return target
