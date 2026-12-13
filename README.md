# OmniPlay for Linux

A fullscreen, controller-friendly game library for Linux handhelds and living-room PCs. Launch games locally, switch systems and resume supported RetroArch sessions. No browser, account or remote game server required.

## Install

For Ubuntu 26.04 x86-64 with Universe enabled, close the previous app and run this once as your normal desktop user. The installer asks for sudo to install system packages. Allow several GB of space for games, engines and runtimes.

```bash
(
  set -e
  work=$(mktemp -d)
  cd "$work"
  base=https://github.com/maxlpld/OmniPlay/releases/download/v0.3.0
  file=OmniPlay-0.3.0-Linux.zip
  curl -fLO "$base/$file"
  curl -fLO "$base/$file.sha256"
  sha256sum -c "$file.sha256"
  python3 -m zipfile -e "$file" .
  bash OmniPlay-0.3.0/setup-linux.sh
)
```

Already downloaded the ZIP? Extract it and run `bash setup-linux.sh` inside the extracted folder. Add `--autostart` for fullscreen launch at graphical login. Start it later from Applications → OmniPlay Console. The installer replaces the previous launcher in place. It keeps games and saves. No second Flatpak setup command is needed.

## First launch

RetroArch and native cores for Game Boy, GBC, GBA, NES and SNES come from APT. Inside OmniPlay the main queue installs missing packages from the stable Flathub catalog for this user. The setup progress bar counts completed packages. Games already installed can be played while setup continues. Select **Engines → Set up missing consoles** to retry. Optional standalone packages such as Flycast use the Install button.

| Console | First-run download |
| --- | --- |
| N64, DS, 3DS | RMG, melonDS, Azahar |
| GameCube, Wii, Wii U | Dolphin, Cemu |
| Switch 1 | Eden, community build unverified by Eden contributors |
| PS1, PS2, PSP, PS3 | DuckStation, PCSX2, PPSSPP, RPCS3 |
| PS4 | shadPS4, experimental |
| Original Xbox | xemu |

Games, BIOS, keys and proprietary firmware are not included. Individual emulator processes own the game window and may show a first-run wizard or require controller mapping. No automatic Xbox 360 package is configured. Xbox One, Series, PS5, Switch 2 and Vita have library entries only. These are Linux alpha builds. Check the [test report](TESTING.md) for what was exercised.

## Updates

The app checks the public GitHub stable channel on startup. **Settings → Check for updates** checks manually. **Update & restart** downloads an available release, verifies the archive against the GitHub asset digest, stages the runtime and restarts the installed launcher. Finish games and installations first. View **Update log** or **Installation log** in the app. Updates replace OmniPlay only. System dependencies and emulator updates remain with APT and Flatpak.

The previous application is retained at ~/.local/share/omniplay-app.previous after an in-app update. If launch fails, close OmniPlay and reinstall a known working release. For removal, run `bash uninstall.sh` from the extracted version. Games, save data, emulator packages and the Flathub remote are retained.

## Package selection and trust

The engine choices follow the [EmuDeck Linux ecosystem](https://emudeck.github.io/emulators/steamos/supported-emulators/) and [system compatibility guide](https://emudeck.github.io/cheat-sheet/). Check each publisher and its permissions before installing. [Eden](https://flathub.org/apps/dev.eden_emu.eden) is community packaged. [shadPS4](https://flathub.org/apps/net.shadps4.shadPS4) is experimental. [xemu](https://xemu.app/docs/required-files/) requires owner-provided system files. A catalog listing does not certify safety or compatibility.

The installer pins the Flathub remote signing key digest and uses Flatpak GPG verification. The allowed IDs are in engines.py. Existing custom and native programs have priority and remain your responsibility. Flatpak launches request read-only access to the game directory in addition to the package's existing permissions. Keep games in a dedicated directory. GitHub release checksums detect corruption. They are not independent publisher signatures.

## Prove the setup in two minutes

1. Choose **Add Beacon** on Home or Import. The details should say RetroArch and mgba. If they do not, check Engines. A custom standalone mGBA override takes precedence for new entries. Switch Beacon to RetroArch in game details.
2. Select Play. Use the D-pad to move the white square onto the orange one. Each pickup adds a marker. Beacon is a small emulation test built for mGBA. It has no vendor boot logo and may fail with strict BIOS boot.
3. Press Start + Select for the RetroArch quick menu, or F1. Choose Quit RetroArch from the main menu or use L1 + R1 + Start + Select. Use your controller's mapped RetroPad buttons. Save in-game first where possible.
4. Check for **Resume**, open another game, then resume Beacon. An existing auto-state file enables Resume. A changed file triggers a save notice. Only the core can verify whether loading succeeds. Inspect Settings → Last game log if a state is rejected.

## Add games

- Place files in ~/Games/OmniPlay for scanning at console startup or choose Import → Scan inbox. Other folders and removable drives can be scanned in place. Maintain stable mount paths. Removing an entry keeps the original game and saves, and skips its path on future scans. Reimport the file explicitly to undo that choice.
- Use subfolders named ps1, ps2, gc, wii, xbox, x360, switch or switch2 for ambiguous formats. The scanner checks known extensions, selected disc headers, directory layouts and folder names. Automatic classification is a hint, not integrity or compatibility verification. An individual ambiguous file requires a console selection. Folder scans offer Review. Scans stop at 10,000 files. Split larger collections. Keep CUE/BIN and GDI tracks together. ZIP, 7z and RAR need manual extraction.
- To use local artwork, put a same-stem JPG, PNG or WebP up to 5 MiB next to the game. Restart after changing artwork.
- Direct download accepts a public HTTPS link ending in a supported single-file extension. Use only trusted games you have permission to download. Paste a publisher SHA-256 if available. The destination is the inbox. No overwrites, automatic execution, authenticated storefronts, torrent handling or archive extraction. Transfers are single-job, with a 128 GiB cap and 512 MiB disk reserve. Interrupted downloads cannot resume. No external catalog or universal commercial download service is provided.

## What runs

There are 33 library categories. A listed system does not guarantee playback. Open Engines to check availability. A detected program may still require initial setup.

| Systems | Playback path and limits |
| --- | --- |
| GB, GBC, GBA | Native RetroArch with mGBA, or standalone mGBA. GBA tested headlessly with Beacon. |
| NES, SNES, Mega Drive, Master System, Game Gear, PC Engine, Atari 2600, Lynx | Matching native cores, see managed.py. Some have standalone alternatives. |
| N64, DS, PS1 | Selected native cores or RMG, melonDS, DuckStation. Configure analog controls, touch layout or BIOS as required. |
| 3DS, GameCube, Wii, Wii U | Azahar with compatible decrypted CCI, Dolphin or Cemu. Configure touch, motion and controller ports in the emulator. |
| PSP, PS2, PS3, Dreamcast | PPSSPP, PCSX2, RPCS3 or Flycast. May need firmware, BIOS or an installed game entry point. |
| Xbox, Saturn, Sega CD | Xbox disc image with xemu and its required system files. Saturn and Sega CD need custom launchers. |
| Xbox 360 | Custom launcher only. |
| Switch, PS4 | Experimental Eden and shadPS4 adapters. |
| Xbox One, Xbox Series, PS5, Switch 2, Vita | Catalog only. No local execution in this release. |

PKG files are catalog entries. Use compatible installed entry points for playable systems. Some packages and executable files require a manual platform choice. No DRM removal is performed.

## Saves and picture

Managed mode is selected for new games when a matching native core exists and there is no custom override. Previously played standalone titles retain their route. The runner is pinned after launch. Switching runners does not migrate saves. Put custom native cores in a trusted directory and export OMNIPLAY_CORES before launching if needed.

Managed sessions request fullscreen, VSync, original aspect ratio, periodic SRAM flush every ten seconds and auto-state on normal exit. Sharp fit, integer scaling and smooth filtering are available under Settings. Choose integer for crisp pixel grids, sharp fit to fill more of the screen and smooth fit for softer edges. Standalone engines own their resolution, frame pacing, input, pause and save options.

The library, logs and managed sessions live under ~/.local/share/omniplay. Back up the entire directory while games are closed. Sessions are keyed by absolute game path and system. Moving a ROM or changing a mount path changes its save location. The previous checkpoint is copied before a managed launch. Recover previous session restores that copy and retains the displaced state as before-restore.auto. Start fresh skips loading for one launch. Neither action deletes normal save files, but older states may carry older in-game memory. Core updates, overrides, unsupported serialization and hardcore modes can invalidate states. Keep normal in-game saves. Force stop, crashes and power loss can discard progress. Only one emulator session runs at once.

## Dock and controllers

Settings → Pair controllers scans for nearby devices for seven seconds. Choose a recognized device to pair, trust and connect. Press a button on each. Controllers requiring a PIN or a separate pairing agent may need system setup. Standard-mapped gamepads can navigate with stick or D-pad, A selects, B returns, LB/RB switch tabs. Use left/right on focused selectors. The arcade demo supports two pads or arrows and W/S. Start or Space pauses. Gamepad order may include the integrated controller. For local multiplayer, assign the desired ports in the emulator and use a game that supports local players.

Auto layout checks Linux DRM connectors for external HDMI or DisplayPort and enlarges the launcher when detected. Settings cycles auto, TV and handheld. Linux controls display routing, audio and refresh rate. Set the TV as primary or mirror before launching. Start with 1080p at 60 Hz. Exit a game before docking or undocking. The launcher cannot guarantee seamless display migration for a running emulator.

## Development

Use python3 -m unittest discover -s tests for the core suite. Run python3 package.py to produce the Linux ZIP and checksum. The release workflow tests and builds pushes that change VERSION on main. Change VERSION and CHANGELOG.md together. A fresh version is required for every published release. The diagnostic --no-browser option runs the backend alone for automated tests. Keep its temporary token private.
