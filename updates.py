"""GitHub stable releases. Validate origin, size, digest and package layout before activation."""

import hashlib, json, os, re, shutil, tempfile, threading, time, urllib.request, urllib.error, zipfile
from pathlib import Path
from urllib.parse import urlsplit
from package import RUNTIME

REPO = "maxlpld/OmniPlay"
API = "https://api.github.com/repos/" + REPO
MAX = 32 * 1024**2


def version(tag):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        raise ValueError("Unexpected release version")
    return tuple(map(int, tag.lstrip("v").split(".")))


def get(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "OmniPlay-Linux"}),
        timeout=15,
    ) as response:
        if response.url != url:
            raise ValueError("Repository moved")
        return json.loads(response.read(2 * 1024**2))


def latest(current):
    if get(API)["id"] != 1494740336:
        raise ValueError("Repository identity changed")
    try:
        r = get(API + "/releases/latest")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    tag = r["tag_name"]
    if r["draft"] or r["prerelease"] or version(tag) <= version(current):
        return None
    v = tag.removeprefix("v")
    name = f"OmniPlay-{v}-Linux.zip"
    address = f"https://github.com/{REPO}/releases/download/v{v}/{name}"
    for a in r["assets"]:
        if (
            a["name"] == name
            and a["browser_download_url"] == address
            and 0 < a["size"] <= MAX
            and re.fullmatch("sha256:[a-f0-9]{64}", a.get("digest") or "")
        ):
            return v, address, a["size"], a["digest"][7:]
    raise ValueError("No verified Linux package available")


def stage(archive, dest, v, digest):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("Checksum mismatch")
    with zipfile.ZipFile(archive) as z:
        files = RUNTIME + ["package.py"]
        if sum(i.file_size for i in z.infolist()) > MAX:
            raise ValueError("Oversized update")
        for name in files:
            entry = f"OmniPlay-{v}/" + name
            if z.namelist().count(entry) != 1:
                raise ValueError("Missing or duplicate " + name)
            data = z.read(entry)
            if name.endswith(".py"):
                compile(data, name, "exec")
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        if (dest / "VERSION").read_text().strip() != v:
            raise ValueError("Version mismatch")


def activate(root, staged):
    backup = root.with_name("omniplay-app.previous")
    if backup.exists():
        shutil.rmtree(backup)
    root.rename(backup)
    try:
        staged.rename(root)
    except Exception:
        backup.rename(root)
        raise


class Updates:
    def __init__(self, path, root, current):
        self.path = path
        self.root = root
        self.current = current
        self.asset = None
        self.restart = False
        self.info = dict(phase="idle", message="Ready", percent=0)

    def report(self, phase, message, percent=0):
        self.info = dict(phase=phase, message=message, percent=percent)
        with (self.path / "update.log").open("a") as log:
            print(time.ctime(), message, file=log)

    def begin(self, install=False):
        if self.info["phase"] in ("working", "restart"):
            raise ValueError("Update already in progress.")
        if install and not self.asset:
            raise ValueError("Check for updates first.")
        self.report(
            "working", "Downloading update" if install else "Checking for updates"
        )
        threading.Thread(target=self.worker, args=(install,), daemon=True).start()

    def worker(self, install):
        try:
            if not install:
                self.asset = latest(self.current)
                if self.asset:
                    self.report("available", "Version " + self.asset[0] + " available")
                else:
                    self.report("current", "No newer release found")
                return
            if self.root != Path.home() / ".local/share/omniplay-app":
                raise ValueError("Updates require an installed copy")
            v, url, size, digest = self.asset
            with tempfile.TemporaryDirectory(dir=self.root.parent) as temp:
                archive = Path(temp) / "update.zip"
                dest = Path(temp) / "next"
                with urllib.request.urlopen(url, timeout=45) as response, archive.open(
                    "wb"
                ) as out:
                    u = urlsplit(response.url)
                    if u.scheme != "https" or u.hostname not in [
                        "github.com",
                        "release-assets.githubusercontent.com",
                        "objects.githubusercontent.com",
                    ]:
                        raise ValueError("Unexpected asset host")
                    while chunk := response.read(65536):
                        out.write(chunk)
                        if out.tell() > size:
                            raise ValueError("Oversized package")
                        self.info["percent"] = int(85 * out.tell() / size)
                    if out.tell() != size:
                        raise ValueError("Incomplete download")
                self.report("working", "Verifying version " + v, 90)
                stage(archive, dest, v, digest)
                self.report("working", "Installing update", 96)
                if (self.root / ".provision").exists():
                    (dest / ".provision").touch()
                activate(self.root, dest)
            self.report("restart", "Installed " + v + " · restarting", 100)
            time.sleep(1.5)
            self.restart = True
        except Exception as exc:
            self.report("error", "Update unavailable · " + str(exc))
