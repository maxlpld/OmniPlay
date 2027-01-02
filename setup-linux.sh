#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo "Run without sudo. Only package installation needs it.";exit 1; }
command -v apt-get >/dev/null || { echo 'This one-step installer targets Ubuntu and Debian.';exit 1; }
launch=true
if [[ ${1:-} == --no-launch ]]; then
  launch=false
  shift
fi
echo "[1/4] Installing system and protection tools…"
sudo apt-get update
packages=(python3 python3-pyqt6.qtwebengine python3-pyqt6 flatpak bluez libsdl2-2.0-0 libxres1)
packages+=(libopengl0 libglx0 libx11-xcb1 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xkb1 libxcb-randr0 libxcb-render-util0 libxcb-xinerama0 libxcb-sync1 libxcb-xfixes0 libxrandr2 libxi6 libxss1 libxtst6 libwayland-client0 libwayland-cursor0 libwayland-egl1 libgl1 libegl1 libpulse0)
packages+=(libvulkan1 mesa-vulkan-drivers libxcb-cursor0 libxkbcommon-x11-0)
packages+=(bubblewrap clamav clamav-freshclam libarchive-tools)
packages+=(podman crun uidmap file yara xvfb x11-xkb-utils libxtst6 ca-certificates gpgv fonts-liberation)
if ! /usr/bin/python3 -c 'import managed,sys; sys.exit(not managed.BUNDLED_BRIDGE)' 2>/dev/null; then
    packages+=(gcc libc6-dev)
fi
engines=(retroarch libretro-mgba libretro-nestopia)
for extra in libretro-snes9x retroarch-assets retroarch-joypad-autoconfig libretro-core-info libretro-genesisplusgx libretro-desmume libretro-mupen64plus-next libretro-stella libretro-handy libretro-mednafen-pce-fast libretro-pcsx-rearmed; do
  if LC_ALL=C apt-cache policy "$extra" 2>/dev/null | grep -E 'Candidate: [^(]' >/dev/null; then
    engines+=("$extra")
  fi
done
sudo apt-get install -y "${packages[@]}"
if ! systemctl is-active --quiet clamav-freshclam; then
    sudo freshclam || echo "Waiting for antivirus updates…"
fi
/usr/bin/python3 -c 'from PyQt6.QtWebEngineWidgets import QWebEngineView'

echo "[2/4] Preparing the private browser and native emulators…"
engine_store="$HOME/.local/share/omniplay/engines"
install -d -m 700 "$engine_store"
staging=$(mktemp -d "$engine_store/.native-XXXXXX")
trap 'rm -rf -- "$staging"' EXIT
if [[ ! -x /opt/brave.com/brave/brave ]]; then
    echo "Verifying the signed Brave Linux package…"
    /usr/bin/python3 -c 'from devices import fetch_browser; from pathlib import Path; import sys; fetch_browser(Path(sys.argv[1]))' "$staging"
    browser_deps=$(dpkg-deb -f "$staging/brave.deb" Depends | /usr/bin/python3 -c '
import sys
print(",".join(item for item in sys.stdin.read().split(",") if item.strip() != "brave-keyring"))')
    sudo apt-get satisfy -y --no-install-recommends "$browser_deps"
    dpkg-deb -x "$staging/brave.deb" "$staging/browser"
    test -x "$staging/browser/opt/brave.com/brave/brave"
    touch "$staging/browser/verified"
    if [[ -d "$engine_store/browser" ]]; then mv -T "$engine_store/browser" "$staging/old-browser"; fi
    if ! mv -T "$staging/browser" "$engine_store/browser"; then
        if [[ -d "$staging/old-browser" ]]; then mv -T "$staging/old-browser" "$engine_store/browser"; fi
        exit 1
    fi
fi
(
    cd "$staging"
    apt-get download "${engines[@]}"
    # Install shared libraries without registering the emulator applications.
    dependencies=()
    for archive in ./*.deb; do
        # The private RetroArch binary satisfies the frontend relationship.
        depends=$(dpkg-deb -f "$archive" Depends | python3 -c '
import re, sys
fields = sys.stdin.read().strip().split(",")
def private_frontend(clause):
    return all(re.split(r"[:\s(]", part.strip(), 1)[0] in {"retroarch", "libretro-frontend"}
               for part in clause.split("|"))
print(",".join(field for field in fields if field.strip() and not private_frontend(field)))
')
        if [[ -n $depends ]]; then dependencies+=("$depends"); fi
        dpkg-deb -x "$archive" files
    done
    if (("${#dependencies[@]}")); then sudo apt-get satisfy -y --no-install-recommends "${dependencies[@]}"; fi
    files/usr/bin/retroarch --version >/dev/null
)
if [[ -d "$engine_store/native" ]]; then mv -T "$engine_store/native" "$staging/previous"; fi
if ! mv -T "$staging/files" "$engine_store/native"; then
    if [[ -d "$staging/previous" ]]; then mv -T "$staging/previous" "$engine_store/native"; fi
    exit 1
fi
rm -rf -- "$staging"
trap - EXIT
/usr/bin/python3 -c 'from pathlib import Path; import managed; managed.bridge_path(Path.home()/".local/share/omniplay")'
echo "[3/4] Installing console support. This can take several GB…"
/usr/bin/python3 provision.py
echo "[4/4] Testing protection on the included Beacon game…"
/usr/bin/python3 - <<'CHECK'
from pathlib import Path
import downloads, time
for attempt in range(31):
    warning = downloads.scan(Path("extras/Beacon.gba").resolve(), {})
    if not warning:
        break
    if attempt == 30 or "ClamAV" not in warning or "flagged" in warning:
        raise SystemExit("Protection test failed. " + warning + " Retry the installer after correcting this problem.")
    if attempt == 0:
        print("Waiting for the first antivirus database update…", flush=True)
    time.sleep(10)
CHECK
echo "Checking GBA playback in a disposable session…"
/usr/bin/python3 -c 'from provision import smoke, verify_openbios; verify_openbios(); smoke()'
echo "Preparing Switch 2 support…"
/usr/bin/python3 - <<'SWITCH2'
from pathlib import Path
from provision import ensure_switch2
try:
    ensure_switch2(Path.home() / ".local/share/omniplay", {})
except Exception as exc:
    print("Switch 2 setup will retry on Play.", exc)
SWITCH2
bash install.sh "$@"
touch "$HOME/.local/share/omniplay-app/.provision"
if [[ $launch == true ]]; then
  exec "$HOME/.local/bin/omniplay"
fi
