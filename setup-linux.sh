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
packages=(python3 python3-pyqt6.qtwebengine python3-pyqt6 flatpak bluez retroarch libretro-mgba libretro-nestopia libretro-snes9x)
for extra in retroarch-assets retroarch-joypad-autoconfig libretro-core-info libretro-genesisplusgx libretro-desmume libretro-mupen64plus-next;do
  if apt-cache show "$extra" 2>/dev/null | grep '^Package:' >/dev/null;then packages+=("$extra");fi
done
sudo apt-get install -y "${packages[@]}"
/usr/bin/python3 -c 'from PyQt6.QtWebEngineWidgets import QWebEngineView'
bash install.sh "$@"
touch "$HOME/.local/share/omniplay-app/.provision"
if [[ $launch == true ]]; then
  exec "$HOME/.local/bin/omniplay" --console
fi
