# OMNIS for Linux

OMNIS is the new name for OmniPlay. Existing installations keep their library, saves, install paths and update channel.

A fullscreen, controller-friendly game library for Linux handhelds and living-room PCs. Launch games locally, switch systems and resume supported RetroArch sessions. No browser, account or remote game server required.

## Install

For Ubuntu 26.04 x86-64 with Universe enabled, close the previous app and run this once as your normal desktop user. The installer asks for sudo to install system packages. Allow several GB of space for games, engines and runtimes.

```bash
curl -fsSL https://github.com/maxlpld/OmniPlay/releases/latest/download/install-desktop.sh | bash
```

For a fresh install or upgrade from 0.10, run the command once. Keep the terminal open while OMNIS installs the native cores and private Flatpaks. Setup checks the scanner, plays 120 frames of Beacon in a temporary sandbox and checks for a save state. It opens OMNIS after those checks pass. Existing games and saves stay in place.

Choose **Choose game** on Home or **+ → Choose game**, pick a file, then press **Play**. For a trusted HTTPS link choose **Download game** or use private Brave. Folder selection starts a batch import. Use More options for manual paths, console selection and optional original deletion. The default keeps originals.

## Players## Players and shared games

Select your portrait or open **Settings → Players**. Choose a name and one of six portraits or a photo from your device. Edit a player to rename them or switch the active player. One player launches immediately. With two or more, choose who is playing each time you launch a game.

![Player selection before launching Beacon](docs/players.png)

Everyone shares the library and favorites. Each player gets their own play history for emulated titles, managed saves, resume points and recovery copies. Player 1 keeps the original session paths. New standalone sessions use separate home and configuration directories by player and game. Existing Player 1 standalone data stays in its original location. Standalone engines may require setup of firmware or preferences for a new player or title. Custom engines can ignore these directories. Profiles are for save separation and provide no login or access control.

## Storage

**Settings → Storage** shows free space on the OMNIS drive and lists games largest first. Game sizes are file sizes or Steam's reported installation sizes. Save data includes dedicated configuration and caches. Shared legacy data and externally managed saves are excluded. Linked and Steam games can live on different drives.

- **Remove game · keep saves** removes the OMNIS copy for everyone. Reimport the same game with matching console, format and SHA-256 to reconnect saves, even from a new path or archive. You can delete retained data later under **Kept saves**.
- **Remove game and all players’ saves** deletes the stored game and the dedicated data of every player after confirmation. Shared legacy emulator files are preserved to protect other games.
- **Remove listing** leaves externally linked files in place. For Steam installations, confirm removal in Steam and refresh storage afterwards.

## Steam

Sign in using the Linux Steam client, then choose **Settings → Steam → Connect Steam**. OMNIS reads the most recent local account and installed manifests, including additional libraries. It supports native Steam, Flatpak and Snap. The Steam console filter appears when games are found. Use Refresh after installing or uninstalling a game. No Steam password is needed in OMNIS.

For optional access to owned titles that are not installed, supply your own [Steam Web API key](https://steamcommunity.com/dev/apikey) for one sync. OMNIS requests [GetOwnedGames](https://partner.steamgames.com/doc/webapi/IPlayerService#GetOwnedGames) over HTTPS. Game details must be visible to the requesting account. The key is not stored. The list is cached until resynced or disconnected. Covers use Steam's local cache or Steam's CDN. Disconnecting leaves Steam files and saves alone.

Steam launches, installs and removes titles through its own client, outside the emulator sandbox. The picker does not change Steam accounts or isolate Steam saves. Switch accounts in Steam for separate cloud saves. OMNIS cannot guarantee Steam Play compatibility or control those games through its emulator pause menu.

## Wii Remotes

Open **Settings → Controllers → Wii Remotes** and choose the player count. OMNIS configures Dolphin for real remotes and continuous scanning on the next Wii launch. Turn on Linux Bluetooth, start a game, and press the red SYNC button on the remote. With a USB DolphinBar, select mode 4 and sync the remote to the bar. Use an infrared bar above or below the screen for pointer games and match its position in Settings. Nunchuk, Classic Controller and MotionPlus connect to the real remote directly. The Balance Board has its own toggle and SYNC button. Adapter and accessory support can vary. The in-app guide covers both connection methods.

## Handheld and TV

In **Settings → DS & 3DS**, choose **ASUS ROG Ally** or **Other Linux handheld**. In-window DS playback emphasizes the top screen in landscape and stacks the two screens in portrait.

- **Handheld alone:** Automatic chooses a layout from the active display orientation. On a landscape display, melonDS can follow which screen the game uses most. Azahar emphasizes the top screen. Choose balanced, stacked, or the screen to emphasize. Azahar also accepts a 1×–4× ratio.
- **Extended desktop:** Choose **Top on TV · touch on handheld** or **Both screens on TV**. Connect the TV and choose Extend in Linux before launching. Charging and mirrored displays do not trigger split mode. If your desktop uses generic display names or has multiple external outputs, choose the TV connector in Settings. Exit the game before docking, undocking or switching the layout.
- **Engines:** Split mode uses standalone melonDS 1.x or Azahar and X11/XWayland with XRandR and an EWMH window manager. Pure Wayland or a compositor which rejects automatic window placement can fall back to a single display or require manually moving the windows. Previously played RetroArch DS games keep their runner and save path. Select standalone melonDS from the game's runner menu when you want split mode. Standalone and RetroArch saves are stored separately. Native melonDS needs a generated TOML configuration first. Use current Flathub builds for the tested configuration format. OMNIS requests software rendering for split melonDS sessions to avoid the [second OpenGL context startup hang](https://github.com/melonDS-emu/melonDS/issues/2708). Other sessions use your saved renderer. Emulator-specific overrides may affect layouts.

## Automatic emulator setup

Setup installs RetroArch and available native cores from APT, then the private Flathub queue below plus mGBA, Snes9x and Flycast. Unavailable packages retry once. The installed launcher retries missing approved standalone packages when needed. Settings → Engines has the installation log and manual controls.

| Console | Installed during setup |
| --- | --- |
| N64, DS, 3DS | RMG, melonDS, Azahar |
| GameCube, Wii, Wii U | Dolphin, Cemu |
| Switch 1 | Eden, community build unverified by Eden contributors |
| PS1, PS2, PSP, PS3 | DuckStation, PCSX2, PPSSPP, RPCS3 |
| PS4 | shadPS4, experimental |
| Original Xbox | xemu |

### Nintendo Switch 2 · experimental

Choose **Import → Choose game**, select one complete `.nup` game, then press **Play**. OMNIS recognizes the format automatically. No separate Switch 2 firmware or key import is needed. Original Switch setup still uses Eden. Switch 2 entries in other formats remain library-only. Renaming a file does not convert it. A folder of loose files, separate updates or DLC alone cannot be launched through this adapter.

The Linux installer downloads [Eglantine 1.3.0](https://github.com/Eglantine-Community/Eglantine/releases/tag/v1.3.0) from the upstream project. Existing installations fetch it on first Play. Internet is required for the initial download. OMNIS verifies the pinned SHA-256 and runs ClamAV before executing it inside Bubblewrap with a read-only game, isolated player data and offline networking. The AppImage extracts in temporary sandbox storage. Normal game scans and profile separation apply. Allow room for the game copy and the 102 MB engine.

Requires x86-64 Linux, glibc 2.39 or newer, suitable Vulkan drivers and hardware. Game compatibility, controller mapping and performance vary. Header checks catch common file mistakes but do not validate complete game contents. No commercial games are included or tested.

### Console files

Choose **Import → Console files**, or press Play and follow the missing-file prompt. Select the files once. OMNIS copies them into local storage, checks them again when staging a game, and retries the pending launch after the final required import. The list shows imports in OMNIS. Existing emulator files may also work without appearing on this list.

| Console | Choose | Automatic setup for isolated Linux profiles |
| --- | --- | --- |
| PlayStation | Optional 512 KiB BIOS | DuckStation gets OpenBIOS by default. |
| PlayStation 2 | 4 or 8 MiB BIOS (.bin, .rom or .bios) | PCSX2 initializes its config and OMNIS selects the imported BIOS. |
| PlayStation 3 | PS3UPDAT.PUP | RPCS3 runs its headless installer for each new game profile. |
| Original Xbox | 512-byte MCPX, flash BIOS and a standalone QCOW2 disk | xemu gets file paths and a private copy of the disk. Existing disks keep saves. |
| Switch | prod.keys, firmware ZIP with 32-hex-digit .nca filenames, optional title.keys | OMNIS places files in Eden's profile. ZIP expansion is limited to 1 GiB and 1,024 entries. |

Use files you are authorized to use. The installer and releases contain no personal system files. OMNIS stores imports under the library's system-files folder. The emulator receives its own copies or read-only access during setup. These files are local and unencrypted. Keep your backups private. A failed import discards the temporary copy and preserves your original and previous import. Import checks cannot establish firmware authenticity, key validity, game compatibility or freedom from malware. Disk copies and firmware installations can take extra space per game and player.

### Automatic BIOS setup

DuckStation receives [PCSX-Redux OpenBIOS](https://github.com/RetroPortingToolKit/psxrecomp/tree/9a3c0c93dfff0091a33f99d3e39b04c52f48233e/bios) when the selected profile has no PS1 BIOS and no compatible local image is found. The build pins the 512 KiB image by SHA-256. See LICENSE for notices. Compatibility varies by game.

OMNIS checks existing per-game and shared emulator folders, including the usual DuckStation and PCSX2 Linux and Flatpak folders. You can also put a personal BIOS in `~/Games/OmniPlay/BIOS/PS1` or `~/Games/OmniPlay/BIOS/PS2` once. Use a .bin, .rom or .bios file. OMNIS checks size, scans before use and copies into empty sandbox profiles without changing existing BIOS files. Size alone cannot validate BIOS compatibility. Custom executables and legacy external Flatpak profiles handle their own setup.

Commercial games, proprietary firmware and keys are not included. Standalone emulators own the game window and may show a first-run wizard or require controller mapping. No automatic Xbox 360 package is configured. Xbox One, Series, PS5 and Vita have library entries only. These are Linux alpha builds. Check the [test report](TESTING.md) for what was exercised.

## Home and controls

OMNIS starts in a desktop window. **F11** toggles console mode. Use the arrow keys or a controller to browse the shelf, Enter or A to select, and Esc or B to go back. Choose **…** for game details and **+** to import. **Power** offers Quit, Sleep and Shut down. Exit games first.

**Settings → Gameplay → Play inside OMNIS** is on by default. Game details show **In OMNIS** for supported software cores. These include DeSmuME for DS, mGBA, Nestopia, Snes9x and Genesis Plus GX. The game runs in an isolated RetroArch process. A small native adapter sends its pixels to the app through shared memory. The release includes the adapter and the installer sets up SDL2.

- **Pause** with Esc, F1, Start + Select, the controller guide button, a right click or a tap in the top right corner. The game stays visible behind the menu. Change volume, picture scaling, keyboard bindings, performance display or the DS screen layout. Choose **Resume** to continue or **Save and exit** to request a resume point. Some cores lack save states. Keep an in-game save too.
- **Settings → Keyboard** has QWERTY, AZERTY and QWERTZ presets. Select a control and press a key to customize it. Assigning a key already in use swaps the two controls. The keyboard stays active with controllers attached. Up to four SDL controllers can provide input when the core and game support multiplayer.
- **Settings → Gameplay → Performance** places FPS in any corner. Select **FPS + frame time** for average milliseconds per emulated frame. This measures core iterations over the last second. The panel and monitor can refresh at different rates.
- **Nintendo DS** uses JIT where available and native internal resolution. Choose Compatibility for games that have problems with JIT. Audio starts at 80 ms. Try 96 or 128 ms for crackling, or 48 or 64 ms for delayed sound. Processor and buffer changes apply at next launch. Tap the lower screen directly or use I/J/K/L and Space by default.
- **Standalone emulators and other cores** use their own menus and controls. With **Play inside OMNIS** on, the launcher requests X11 or XWayland and attaches a compatible game window to OMNIS. This includes Dolphin. The emulator window may briefly appear during launch. Close the window to request a normal emulator exit. Confirm any prompts. Pure Wayland sessions, unsupported window managers, dialogs and dedicated TV layouts can use separate windows. Restart after changing the setting to switch display backends. If your DS game uses standalone melonDS, choose **… → Use RetroArch** when DeSmuME is installed to use the native player. These two engines keep separate saves.

For recognized Wii and GameCube headers, OMNIS first looks up the disc ID on GameTDB. For supported platforms it also searches [Libretro's public collection](https://github.com/libretro/libretro-thumbnails) by console and title. OMNIS caches matches. Choose **Library → game → Choose cover** to save a PNG, JPEG or WebP for any game. For artwork next to `Example.nds`, use `Example.png` for the cover and `Example.hero.jpg` for a wide background. The respective limits are 5 and 12 MiB.

## Engine storage

A fresh one-command install keeps the managed RetroArch executable and cores in
`~/.local/share/omniplay/engines/native`. Flatpak installs started in OMNIS use
a private installation at `~/.local/share/omniplay/engines/flatpak` and private
profiles under `engines/profiles`. Shared Linux libraries and services are
provided by the distribution. External game files stay in their original folders.

On upgrade, the app hides recognized legacy emulator launchers in the user's
application menu. Existing system packages remain available for legacy game
profiles. To move to the private engine setup, rerun the install command for
RetroArch and choose **Settings → Engines → Set up engines** for standalone engines.
OMNIS copies existing Flatpak profiles when it first installs the private
version. See Console files for guided standalone setup.

## Uninstall

Exit OMNIS before using the terminal commands. You can also open **Settings → System → Uninstall OMNIS**.

- Keep the library, inbox, games and saves.

  ```bash
  ~/.local/bin/omniplay --uninstall
  ```

- Remove the app and trash all OMNIS data, including the inbox and saves.

  ```bash
  ~/.local/bin/omniplay --uninstall --remove-data
  ```

Both options remove the app and private engine binaries. Imported games living
outside OMNIS, and shared emulator packages installed separately, stay in
place. Legacy desktop entries hidden by OMNIS are restored.

In console mode, move the mouse to show the pointer in menus. It hides after two seconds of inactivity or a keypress. Integrated gameplay keeps it hidden. Separate emulator windows control their own pointers.

## Updates

The app checks the public GitHub stable channel on startup. **Settings → Updates → Check for updates** checks manually. **Update & restart** downloads an available release, verifies the archive against the GitHub asset digest, stages the runtime and restarts the installed launcher. Finish games and installations first. View **Update log** or **Installation log** in the app. Updates replace OMNIS only. System dependencies and emulator updates remain with APT and Flatpak. If upgrading from v0.7.0, run the current release's one-command installer once if you have not already installed the newer browser, malware scanners and sandbox dependencies. It preserves the existing library and saves.

The previous application is retained at ~/.local/share/omniplay-app.previous after an in-app update. If launch fails, close OMNIS and reinstall a known working release. See the uninstall commands above for removal.

## Package selection and trust

The engine choices follow the [EmuDeck Linux ecosystem](https://emudeck.github.io/emulators/steamos/supported-emulators/) and [system compatibility guide](https://emudeck.github.io/cheat-sheet/). Check each publisher and its permissions before installing. [Eden](https://flathub.org/apps/dev.eden_emu.eden) is community packaged. [shadPS4](https://flathub.org/apps/net.shadps4.shadPS4) is experimental. [xemu](https://xemu.app/docs/required-files/) requires owner-provided system files. A catalog listing does not certify safety or compatibility.

The installer pins the Flathub remote signing key digest and uses Flatpak GPG verification. The allowed IDs are in engines.py. Existing custom and native programs have priority and remain your responsibility. OMNIS launches Flatpaks with filesystem permissions reset, selected game files read-only, offline networking and limited device access. Private engines also receive their own writable profile. GitHub release checksums detect corruption. They are not independent publisher signatures.

## Prove the setup in two minutes

1. Choose **+ → Add Beacon**. Look for **In OMNIS** in game details. If necessary, check Settings → Engines for mGBA.
2. Select Play. Move the white square onto the orange one with the D-pad or arrow keys.
3. Press Esc or Start + Select and choose **Save and exit**. Confirm and wait for the game to close.
4. Check for **Resume**, open another game, then resume Beacon. An existing auto-state file enables Resume. A changed file triggers a save notice. Only the core can verify whether loading succeeds. Inspect Settings → System → Last game log if a state is rejected.

## Private Brave (experimental)

Open **Import → Download a game** for saved website shortcuts, an arbitrary public HTTPS address or Brave search. You can also open **Settings → Security & Brave → Open private Brave** in the Linux desktop app. A new browser profile and a separate Xvfb display start inside a rootless Podman container. No container image is downloaded. The browser uses its own namespace sandbox and the container has no direct network interface to the host. OMNIS displays the virtual screen and forwards input. The browser has no mount for your home folder, regular browser profile, desktop display or clipboard. The profile uses temporary memory. The only writable host folder is a fresh, empty download directory. The private network namespace is required. An unsuccessful start blocks the session. Recent Podman with crun and working subordinate IDs is required. Sessions expire after an hour.

1. Browse to a trusted HTTPS site. A connection broker allows public IPv4 destinations on port 443. Some sites will not work. Your public IP remains visible. Avoid logins and sensitive information.
2. After downloading, choose **Finish & check** or press F10 to focus the controls. The browser stops before file selection. Choose one completed game or single-game archive. OMNIS discards the other temporary downloads. **Discard & close** discards everything in the session. A crash may leave temporary files on disk.
3. OMNIS checks both archives and extracted files. Browser and direct downloads with alerts, extra archive members or incomplete coverage are blocked. Large downloads require enough free space for staging, the installed copy and any extracted game. Passing a scan cannot establish that a download is harmless.

OMNIS uses the system Brave binary at `/opt/brave.com/brave/brave` if present. Keep it updated through APT. Otherwise the installer verifies the [Brave Linux](https://brave.com/linux/) signing key, signed package index and package checksum and extracts a private copy without adding an APT source. Rerun the installer regularly to update that copy. The private browser requires refresh after 30 days.

## Import checks and isolation

Choose **+ → Choose game** and select a game or an archive containing one complete game. ZIP, 7z, RAR, tar, tar.gz, tar.bz2 and tar.xz are supported when libarchive can read them. Archive folders are flattened. The importer streams only the selected game to private staging, never runs archive contents, and rejects additional files. It refuses links, unsafe paths, encrypted entries, ambiguous collections and archives exceeding expansion or entry limits. Keep the original media for split images and sets with multiple tracks.

ClamAV checks local signatures, YARA runs a small set of bundled rules for common executable and script patterns, and file identifies suspicious content types. These checks cover new imports, folder scans, Beacon, linked tracks, copied sidecars and older games moved with **Copy to OMNIS**. Archives and extracted games are checked separately. Large titles use 1 GiB sections with 1 MiB overlap for ClamAV and YARA. File type is checked on the original stream. Allow about 1.1 GiB of temporary space. Segmented scans can miss whole-file signatures or structures that span sections. Archive extraction retains its 128 GiB expansion and ratio safeguards. Use **Library → game → Check files** to rescan an earlier entry. A failed rescan blocks playback. A matching SHA-256 confirms the stored bytes match the recorded copy. It cannot certify the original.

- Play compares file metadata with the last successful scan. Unchanged games skip full antivirus and checksum reads. Older entries without a scan record get one automatic check. Changed files and failed scans block playback until **Check files** succeeds. Metadata checks cannot detect new signatures or all tampering. Emulator and firmware checks are separate. New cover and portrait imports also pass through the scanner.
- Failed imports discard private staging and download folders. A positive ClamAV signature on a registered stored game triggers removal of the managed copy and retention of progress. Heuristics and errors block without purging stored data. External originals and linked games remain untouched. Remove suspicious external files separately. Steam runs outside these checks.
- Optional original deletion requires a second confirmation and verification of the stored copy. This bypasses Trash.

- Scanning and extraction use Bubblewrap, read-only inputs, a private temporary filesystem, system call restrictions and resource limits. A failed sandbox cannot trigger extraction or native playback on the host. Native games get read-only access to the title, required components and system resources. Saves and the player profile remain writable. Native standalone emulators now use private profiles under `engines/profiles`. Existing native settings, BIOS files and saves may need migration. Flatpak uses its own sandbox. Some folder-based titles, multiplayer services, device access and accessories may require additional support.
- These boundaries reduce risk. They cannot protect against every exploit, especially through shared X11, graphics, audio, input, kernel or emulator interfaces. Keep the OS, emulators and signatures current. Keep backups. Cover lookups and software updates use the network independently of the player.

## Add games

- **Import file** and folder scans copy supported single-file games into `~/.local/share/omniplay/games/`. For a previous import, close the game and use **Library → game → Copy to OMNIS**. OMNIS reads back the copy, compares SHA-256 hashes and switches the existing entry to the stored file. The game keeps its library ID, play history and original RetroArch session directory. A failed copy leaves the entry linked.
- **Stored in OMNIS** means you can delete the original single game file. Keep any unrelated save files or accessories. **Linked** means the original path is required. Playlists, split images and games that rely on folders should stay together. The uninstall option **Remove all OMNIS data** includes stored copies.

- Place files in ~/Games/OmniPlay for scanning at console startup or choose Import → Scan inbox. Other folders and removable drives can be scanned too. Maintain stable mount paths. Removal skips the original path on future scans. Reimport the file explicitly to undo that choice.
- Use subfolders named ps1, ps2, gc, wii, xbox, x360, switch or switch2 for ambiguous formats. The scanner checks known extensions, selected disc headers, directory layouts and folder names. Automatic classification is a hint, not integrity or compatibility verification. An individual ambiguous file requires a console selection. Folder scans offer Review. Scans stop at 10,000 files. Split larger collections. Keep CUE/BIN and GDI tracks together.
- To use local artwork, put a same-stem JPG, PNG or WebP up to 5 MiB next to the game. Restart after changing artwork.
- Direct download accepts a public HTTPS link ending in a supported game or archive extension. Use only trusted games you have permission to download. Paste a publisher SHA-256 if available. The file stays in temporary storage until checks pass. Interrupted downloads cannot resume.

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
| Switch 2 | Experimental Eglantine adapter for single .nup games. |
| Switch, PS4 | Experimental Eden and shadPS4 adapters. |
| Xbox One, Xbox Series, PS5, Vita | Catalog only. No local execution in this release. |

PKG files are catalog entries. Use compatible installed entry points for playable systems. Some packages and executable files require a manual platform choice. No DRM removal is performed.

## Saves and picture

Managed mode is selected for new games when a matching native core exists and there is no custom override. Previously played standalone titles retain their route. The runner is pinned after launch. Switching runners does not migrate saves. Put custom native cores in a trusted directory and export OMNIPLAY_CORES before launching if needed.

Managed sessions request a save RAM flush every ten seconds and an automatic state on normal exit. Sharp fit, integer scaling and smooth filtering are available under Settings. Choose integer for crisp pixel grids, sharp fit to fill more of the screen and smooth fit for softer edges. Standalone engines own their resolution, frame pacing, input, pause and save options.

The library, logs and managed sessions live under ~/.local/share/omniplay. Back up the entire directory while games are closed. Legacy and linked games use the original path and system for their session key. New copies use stable session IDs. The previous checkpoint is copied before a managed launch. Recover previous session restores that copy and retains the displaced state as before-restore.auto. Start fresh skips loading for one launch. Neither action deletes normal save files, but older states may carry older in-game memory. Core updates, overrides, unsupported serialization and hardcore modes can invalidate states. Keep normal in-game saves. Force stop, crashes and power loss can discard progress. Only one emulator session runs at once.

## Dock and controllers

Settings → Controllers → Pair controllers scans for nearby devices for seven seconds. Choose a recognized device to pair, trust and connect. Press a button on each. Controllers requiring a PIN or a separate pairing agent may need system setup. Standard-mapped gamepads can navigate with stick or D-pad, A selects, B returns, LB/RB switch tabs. Use left/right on focused selectors. The arcade demo supports two pads or arrows and W/S. Start or Space pauses. Gamepad order may include the integrated controller. For local multiplayer, assign the desired ports in the emulator and use a game that supports local players.

Auto layout checks Linux DRM connectors for external HDMI or DisplayPort and enlarges the launcher when detected. Settings cycles auto, TV and handheld. Linux controls display routing, audio and refresh rate. Set the TV as primary or mirror before launching. Start with 1080p at 60 Hz. Exit a game before docking or undocking. The launcher cannot guarantee seamless display migration for a running emulator.

## Development

Use python3 -m unittest discover -s tests for the core suite. To build from source on Linux x86-64, install a C compiler and libc headers. Run python3 package.py to compile bridge.c and produce the Linux ZIP and checksum. The release workflow tests and builds pushes that change VERSION on main. Change VERSION and CHANGELOG.md together. A fresh version is required for every published release. The diagnostic --no-browser option runs the backend alone for automated tests. Keep its temporary token private.
