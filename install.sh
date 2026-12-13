#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ $(uname -s) != Linux ]]; then echo 'Linux installer only. On macOS use python3 omniplay.py.'; exit 1; fi
command -v python3 >/dev/null || { echo 'Install Python 3 first.'; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
app="$HOME/.local/share/omniplay-app"
mkdir -p "$app/web" "$app/licenses" "$HOME/.local/bin" "$HOME/.local/share/applications"
install -m 644 *.py bridge.c VERSION CHANGELOG.md README.md LICENSE "$app/"
mkdir -p "$app/extras" "$HOME/Games/OmniPlay"
install -m 644 extras/Beacon.gba "$app/extras/"
install -m 644 web/* "$app/web/"
install -m 644 licenses/* "$app/licenses/"
cat > "$HOME/.local/bin/omniplay" <<'RUN'
#!/bin/sh
exec /usr/bin/python3 "$HOME/.local/share/omniplay-app/omniplay.py" "$@"
RUN
chmod 755 "$HOME/.local/bin/omniplay"
# Direct executable path, correctly escaped for desktop entry syntax.
python3 - "$HOME/.local/share/applications/omniplay.desktop" "$HOME/.local/bin/omniplay" <<'PYDESKTOP'
import sys
from pathlib import Path
path=sys.argv[2].replace('\\','\\\\').replace('"','\\"').replace('`','\\`').replace('$','\\$').replace('%','%%')
Path(sys.argv[1]).write_text('[Desktop Entry]\nType=Application\nName=OMNIS\nComment=Your local multi-console library\nExec="'+path+'"\nIcon=applications-games\nTerminal=false\nCategories=Game;\n')
PYDESKTOP
# Explicit opt-in; no automatic OS changes by default.
if [[ ${1:-} == --autostart ]]; then
 mkdir -p "$HOME/.config/autostart"
 sed '/^Exec=/s/$/ --console/' "$HOME/.local/share/applications/omniplay.desktop" > "$HOME/.config/autostart/omniplay.desktop"
fi
printf '\nInstalled OMNIS. Start: %s/.local/bin/omniplay\n' "$HOME"
if ! command -v flatpak >/dev/null; then echo 'Optional: install Flatpak for the in-app engine installer.'; fi
