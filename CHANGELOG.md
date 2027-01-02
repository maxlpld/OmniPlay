## Linux 0.14.4

Console menu mouse movement shows the pointer for two seconds. Keyboard input hides it immediately. Integrated gameplay keeps the pointer hidden. Includes the faster game launches from 0.14.3.

## Linux 0.14.3

Full scans run at import, download and manual Check files. Play skips repeat game scanning and hashing for unchanged files. Older games without verification records are scanned once. Changed files require a manual check.

## Linux 0.14.2

- Saved website shortcuts and a public HTTPS address field in Import. All open within the private Brave sandbox using the existing broker and download checks.
- Removed the extra 3 GiB browser display limit. Free-space safeguards and segmented antivirus checks still apply.
- Documented the one-time system dependency setup needed when updating very old installations.

## Linux 0.14.1

- Experimental Nintendo Switch 2 playback with Eglantine 1.3.0. Choose a complete .nup game and press Play. Initial setup requires internet. No separate Switch 2 keys or firmware import.
- The installer and first launch handle the pinned engine download and antivirus check. New game profiles use separate sandbox storage.
- Requires x86-64 Linux with glibc 2.39+ and Vulkan. Compatibility varies. Commercial games remain untested. Existing Switch 2 entries in other formats stay library-only.

## Linux 0.13.0

- Import → Console files shows the required and optional files for five systems. Play opens the matching checklist when files are missing and retries after import.
- Added local staging for DuckStation, PCSX2, RPCS3, xemu and Eden. Original files stay on the device. Existing Xbox virtual disks keep their saves.
- Setup is for managed standalone profiles on Linux. Custom engines and legacy external Flatpak profiles can still require manual setup. Proprietary files are user-supplied. Real commercial firmware and games remain untested.

## Linux 0.12.0

- Large game imports, HTTPS downloads and playback now use overlapping scans. Private Brave calculates its download budget from free space.
- DuckStation gets a scanned OpenBIOS fallback. Existing personal PS1 and PS2 BIOS files can be reused across sandbox profiles. See README for the search paths.
- Scanner errors and detections still block launch. Segmented scanning has limited whole-container visibility. Archive expansion safeguards remain active.

## Linux 0.11.1

- Mount ClamAV verification certificates read-only inside the scanner so current signatures can load.
- Run the one-command installer once to prepare supported consoles and test protected playback. Allow several GB and time for antivirus updates.
- Choose a game directly on Home, import a folder, or download from a trusted source. Press Play when the check finishes. Originals are kept by default.
- All emulated launches rescan before play. Failed checks cannot be bypassed. Positive ClamAV signatures remove the managed game copy and preserve saves. External files stay untouched.
- Compatibility change: incomplete scans now block play, including files over 1800 MiB. Multi-file archives are rejected. Steam is external. Some consoles still require your firmware, keys or BIOS.

## Linux 0.10.0

- Pick a player before launch when several people share the console. Player 1 keeps existing progress. Choose a name and a built-in portrait or local picture.
- Open **Settings → Storage** to see drive capacity, game sizes and per-title save data. Remove a stored game for everyone while keeping progress, or confirm deletion of its dedicated saves. Reimport the identical file to recover retained progress.
- **Settings → Steam** connects to the local Steam client. Sync installed games directly or optionally include owned games with a Steam Web API key. Steam handles launching, installation, removal and cloud saves.

Use **Update & restart** from 0.9.0. Back up your OMNIS folder before upgrading. Existing standalone emulator data stays in place. Custom emulators can have their own save behavior.

## Linux 0.9.0

Run the one-command installer once for YARA, file identification, the virtual display and Brave. Your existing games and saves remain in place.

- Open **Settings → Security & Brave** or **+ → Open private Brave** for an experimental temporary browser. Choose **Finish & check** and select a completed download. Closing the session discards other downloads.
- Browser and direct downloads now require complete local checks. ClamAV signatures, bundled YARA rules, file type and archive checks can all block import. A clean result cannot guarantee safety. Network downloads above 1800 MiB or with additional archive files are blocked.
- Choose **Check files** on a game to rescan it. OMNIS checks stored hashes where available. Modified copies must be checked before playing. Choose **Retry cover** for a missed lookup.
- Improved standalone window detection and reduced Flatpak permissions. Some games and desktop environments still need separate windows. Back up saves before testing unfamiliar software.

## Linux 0.8.0

Run the one-command installer again for Bubblewrap, ClamAV, signature updates and libarchive. This keeps the current library and saves.

- File imports, folder scans, the inbox, downloads and Copy to OMNIS check new games locally. The app warns about detections, missing signatures and incomplete scans. Skipping keeps the original.
- Import one game directly from ZIP, 7z, RAR or tar. OMNIS checks the archive and extracted game separately. Unsafe paths, links, encryption and expansion limits block extraction.
- Keep or permanently delete the original after OMNIS stores a verified copy. Deletion requires a second confirmation. Keep linked games and multi-file sets together.
- Linux playback restricts filesystem and network access. Devices, display servers and writable save data still carry risk. Back up saves. Native standalone games now use private profiles and may need settings or firmware copied over.

## Linux 0.7.1

- Play compatible standalone games, including Dolphin, in the OMNIS window on X11 and XWayland. Native emulator prompts can still appear separately. Split-screen placement takes priority.
- Find Wii and GameCube covers by disc ID and clean up NKit titles in existing libraries. More systems use Libretro artwork. Choose cover works for every system.
- Import file now copies supported single-file games into OMNIS by default and verifies the copy. Existing games and folder scans stay linked until you select **Copy to OMNIS**. Keep the original until the game details say **Stored in OMNIS**.

## Linux 0.7.0

- New Home with a horizontal cover shelf, game artwork, search, settings sidebar and contextual menus in desktop and console modes.
- Play supported software cores directly inside OMNIS. Use Esc, F1 or Start + Select for the pause menu. Change options while paused and choose Resume or Save and exit.
- QWERTY, AZERTY and QWERTZ keyboard presets, individual remapping, controller support, volume, four FPS display positions and average frame time.
- In-window DS uses DeSmuME with adjustable dual screens, JIT where supported, frame pacing and selectable audio buffering.
- The Linux x86-64 installer and in-app update include the native player adapter.

Existing games keep their engine and saves. Standalone engines and hardware-rendered cores still use their own windows, menus and input settings. New keyboard and overlay features apply to games marked In OMNIS.

## Linux 0.6.0

- OmniPlay is now OMNIS. The app header and window use the same icon name as the desktop launcher.
- OMNIS uses the Lounge design with a featured game and a cover gallery, with streamlined navigation in fullscreen. Square cards adapt to different cover proportions.
- The Power menu offers Quit, Sleep and Shut down. Device power actions ask for confirmation and wait for games and background tasks to finish.

This update keeps the existing install paths, library, and saves.

## Linux 0.5.0

- Switch between a normal desktop window and fullscreen console mode with F11 or Settings.
- Keyboard shortcuts and DeSmuME stylus controls work alongside controller mappings. Managed gameplay hides RetroArch notifications, and DS uses direct touch rather than a mouse-tracking crosshair.
- Look up and cache real box art on library tiles, with local artwork taking priority.
- Install engines in the OmniPlay data folder and hide legacy desktop entries on upgrade.
- Uninstall from Settings or the terminal, with a choice to retain games and saves.

## Linux 0.4.1

- Use software rendering for split melonDS sessions to work around a reported OpenGL startup hang. Restore the user's renderer settings on exit.

## Linux 0.4.0

- Use up to four real Wii Remotes in Dolphin, with sensor bar placement and an optional Wii Balance Board. Settings includes pairing instructions for Bluetooth, the DolphinBar, and Wii accessories.
- Choose a desktop, ROG Ally or other handheld profile. DS and 3DS get automatic layout selection and manual choices for screen arrangement and size.
- On a supported extended Linux desktop, put the game on the TV with touch on the handheld, or put both screens on the TV. Display activity is evaluated at launch.

Follow the [setup notes](https://github.com/maxlpld/OmniPlay#handheld-and-tv) for supported emulators and display sessions.

## Linux 0.3.1

- Install OmniPlay with one command using the stable release's `install-desktop.sh` asset. The installer checks the archive checksum, installs dependencies, and opens OmniPlay to set up the emulators.

See the [one-command install guide](https://github.com/maxlpld/OmniPlay#install).

## Linux 0.3.0

- OmniPlay owns its fullscreen Qt window and keeps the local service running for the life of that window. No external browser is required.
- One Ubuntu installer sets up RetroArch and starts the main emulator queue. Missing packages can be retried from Engines.
- Browse files, select an active display and pair compatible Bluetooth controllers inside the launcher.
- Automatic update checks, a manual update button, progress, logs and restart. Stable assets are checked against GitHub's SHA-256 digest.
- Keeps existing library data and managed sessions. Includes the original Beacon test game.

**First install** on Ubuntu 26.04 x86-64 uses the command in the [README](https://github.com/maxlpld/OmniPlay#install). Initial downloads can take several GB. Some packages are community builds, including Eden. Individual emulators may require their own first-run configuration. Xbox 360 requires a custom adapter. Switch 2, PS5 and Xbox One/Series are catalog-only.
