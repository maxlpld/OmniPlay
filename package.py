"""Build only from explicitly listed project files."""

from pathlib import Path
import hashlib, zipfile, re

ROOT = Path(__file__).resolve().parent
RUNTIME = "VERSION omniplay.py engines.py downloads.py platforms.py managed.py provision.py updates.py shell.py devices.py web/app.js web/index.html web/style.css extras/Beacon.gba LICENSE licenses/NX2Apple.txt README.md CHANGELOG.md".split()
FILES = (
    RUNTIME
    + "install.sh install-desktop.sh.in setup-linux.sh uninstall.sh TESTING.md package.py extras/build.py".split()
)


def build():
    version = (ROOT / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Bad version")
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    dest = out / f"OmniPlay-{version}-Linux.zip"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES + sorted(
            "tests/" + p.name for p in (ROOT / "tests").glob("*.py")
        ):
            z.write(ROOT / name, f"OmniPlay-{version}/" + name)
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
