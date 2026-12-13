#!/usr/bin/env bash
set -euo pipefail
rm -f -- "$HOME/.local/bin/omniplay" "$HOME/.local/share/applications/omniplay.desktop" "$HOME/.config/autostart/omniplay.desktop"
rm -rf -- "$HOME/.local/share/omniplay-app"
echo 'Launcher removed. Library data, game files, emulators and saves were retained.'
