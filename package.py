"""Build only from explicitly listed project files."""

from pathlib import Path
import hashlib, zipfile, re, tempfile, base64, platform, sys
import managed, provision, zlib

ROOT = Path(__file__).resolve().parent
RUNTIME = "VERSION omniplay.py engines.py downloads.py platforms.py managed.py provision.py updates.py shell.py devices.py web/app.js web/index.html web/style.css extras/Beacon.gba LICENSE licenses/NX2Apple.txt README.md CHANGELOG.md".split()
FILES = (
    RUNTIME
    + "bridge.c install.sh install-desktop.sh.in setup-linux.sh uninstall.sh TESTING.md package.py extras/build.py".split()
)


def build():
    version = (ROOT / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Bad version")
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    dest = out / f"OmniPlay-{version}-Linux.zip"
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise RuntimeError("Build a Linux x86-64 release on a Linux x86-64 host.")
    with tempfile.TemporaryDirectory() as work:
        binary = Path(work) / "omnis.so"
        managed.compile_bridge(binary)
        payload = base64.b64encode(binary.read_bytes())
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES + sorted(
            "tests/" + p.name for p in (ROOT / "tests").glob("*.py")
        ):
            entry = f"OmniPlay-{version}/" + name
            if name == "provision.py":
                text = (ROOT / name).read_text()
                image = base64.b64encode(zlib.compress(provision.openbios(), 9))
                text, count = re.subn(r"^OPENBIOS_DATA = .*?$", "OPENBIOS_DATA = " + repr(image), text, flags=re.M)
                if count != 1:
                    raise RuntimeError("Missing BIOS payload slot")
                z.writestr(entry, text)
            elif name == "managed.py":
                text = (ROOT / name).read_text()
                text, count = re.subn(
                    r"^BUNDLED_BRIDGE = .*?$",
                    "BUNDLED_BRIDGE = " + repr(payload),
                    text,
                    flags=re.M,
                )
                if count != 1:
                    raise RuntimeError("Missing native payload slot")
                z.writestr(entry, text)
            else:
                z.write(ROOT / name, entry)
    checksum = hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".zip.sha256").write_text(f"{checksum}  {dest.name}\n")
    template = (ROOT / "install-desktop.sh.in").read_text()
    installer = out / "install-desktop.sh"
    installer.write_text(
        template.replace("@VERSION@", version).replace("@SHA256@", checksum)
    )
    installer.chmod(0o755)
    print(dest)


if __name__ == "__main__":
    build()
