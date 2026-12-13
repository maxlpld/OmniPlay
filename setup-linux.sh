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
sudo apt-get update
packages=(python3 python3-pyqt6.qtwebengine python3-pyqt6 flatpak bluez libsdl2-2.0-0 libxres1)
packages+=(bubblewrap clamav clamav-freshclam libarchive-tools)
if ! /usr/bin/python3 -c 'import managed,sys; sys.exit(not managed.BUNDLED_BRIDGE)' 2>/dev/null; then
    packages+=(gcc libc6-dev)
fi
engines=(retroarch libretro-mgba libretro-nestopia libretro-snes9x)
for extra in retroarch-assets retroarch-joypad-autoconfig libretro-core-info libretro-genesisplusgx libretro-desmume libretro-mupen64plus-next; do
  if apt-cache show "$extra" 2>/dev/null | grep '^Package:' >/dev/null; then
    engines+=("$extra")
  fi
done
sudo apt-get install -y "${packages[@]}"
if ! systemctl is-active --quiet clamav-freshclam; then
    sudo freshclam || echo "OMNIS will warn until ClamAV signatures are ready."
fi
/usr/bin/python3 -c 'from PyQt6.QtWebEngineWidgets import QWebEngineView'

engine_store="$HOME/.local/share/omniplay/engines"
install -d -m 700 "$engine_store"
staging=$(mktemp -d "$engine_store/.native-XXXXXX")
trap 'rm -rf -- "$staging"' EXIT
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
bash install.sh "$@"
touch "$HOME/.local/share/omniplay-app/.provision"
if [[ $launch == true ]]; then
  exec "$HOME/.local/bin/omniplay"
fi
