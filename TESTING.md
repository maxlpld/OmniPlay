## Linux 0.14.4

The handheld browser test checks menu pointer movement, idle timeout and keyboard hiding in console mode.

## Linux 0.14.3

Regression tests cover repeated launches without scanning or hashing the game, one-time verification of legacy links, changed file blocking, manual rescans and infected copy cleanup.

# Linux 0.14.2

The browser navigation tests validate HTTPS startup addresses and the container argument. The offline private Brave test exercises that explicit argument using a local fixture. The browser UI smoke test checks the three saved shortcuts and custom address through the browser API without opening those websites. Locally, the original v0.7.0 update staging and activation code also accepted the built release package and left a separate library intact. A dependency upgrade may still be necessary on older installations.

# Linux 0.14.1

The Switch 2 unit tests cover synthetic NUP routing, invalid headers, exact command arguments, tampered downloads, failed scans and cached engine verification. Run python3 tests/switch2_engine.py on an Ubuntu host with the protection tools and network access. This exercises a synthetic header import and the upstream AppImage help command inside the game sandbox. It does not boot a game. Validate Vulkan rendering, audio, input, saves, isolation and exit on physical hardware with a compatible title before reporting gameplay results.

# Linux 0.13.0

Run python3 -m unittest discover -s tests. The console file suite uses synthetic inputs and substitutes the scanner and emulator processes. It exercises failed replacements, link rejection, profile separation, configuration generation, firmware installer invocation, Xbox disk preservation and ZIP validation. The Linux workflow also runs tests/players_ui.py for the real picker and scan with the included OpenBIOS.

Before claiming console compatibility, test each supported standalone engine with authorized local files, a new player, a second game and an existing save. Confirm automatic launch, the absence of first-run prompts and save isolation. These commercial firmware tests have not been performed.

# Linux 0.12.0

Run python3 tests/large_game.py with current ClamAV signatures, Bubblewrap, YARA, file and at least 8 GiB free. It scans the bundled OpenBIOS, imports a 3074 MiB synthetic disc through download staging and verifies a final-section test marker blocks recheck. The unit suite also covers overlapping boundaries, scan failures and BIOS profile isolation. This does not certify commercial game compatibility or emulator firmware setup on physical hardware.

# Linux 0.11.1

Run the unit suite, node tests/arcade.cjs, node --check web/app.js and python3 package.py. The arcade test uses a recording canvas and synthetic keyboard and gamepad inputs. Unit tests cover blocked imports, temporary cleanup, scanner classification, linked files, retention and recovery. Synthetic reports do not measure antivirus effectiveness.

For the real-engine and browser suites below install ClamAV with current signatures, YARA, file and Bubblewrap. Run tests/real_engine.py, tests/players_ui.py, tests/handheld.py and tests/browser_smoke.py. The installer uses a disposable Beacon session and requires an automatic checkpoint. On an Ubuntu target verify the private Flatpak queue, a trusted import and a new player. Check real sound, controllers, GPU and docking separately.

# Linux 0.10.0

Run the standard suite, then run `python3 tests/real_engine.py` with RetroArch and mGBA for two-player isolation, switching, resume and independent writes. Run `python3 tests/players_ui.py` with Playwright and Chromium for the handheld picker, storage and Steam settings. Storage and Steam tests use temporary libraries and mocked client dispatch. To test a live account, sign in with Steam, refresh, open an installed title and check that Steam owns the running game. Confirm other players use separate emulated saves after an upgrade.

# Linux 0.9.0

Run `python3 tests/private_brave.py` on a Linux x86-64 host with the current installer dependencies and working user and network namespaces. This launches the signed Brave binary with a generated offline page, checks the virtual display pixels, clicks the page, verifies the downloaded bytes and tests the YARA executable rule. The test allows no browser egress. The signing key and browser package are fetched when system Brave is absent.

The unit suite also checks incomplete scan handling, quarantine, changed files, private destinations, DNS results containing private addresses and the absence of a fallback when network isolation is unavailable. Test HTTPS browsing, controller input and desktop integration separately on the target machine.

# Linux 0.8.0

Run `python3 -m unittest discover -s tests` on Linux x86-64 with Python 3.11+, Bubblewrap and libarchive. Check for skipped tests on restricted systems. The safety tests exercise archive traversal, links, additional files, missing signatures, changed originals, tampered copies, decision token reuse, linked tracks and sandbox access. They use temporary fixtures.

Run `python3 tests/browser_smoke.py` and `python3 tests/handheld.py` with Playwright and Chromium. The browser test checks keeping the original, deleting a ZIP with explicit confirmation, and running the stored copies.

Check the full installer on Ubuntu with current ClamAV signatures. Test a known homebrew game and a single-game archive. Verify that a missing database produces a warning, Escape keeps originals, and no extraction proceeds when Bubblewrap is unavailable. Test Flatpak game access, audio, controllers and GPU support on the target machine.

# Linux 0.7.1

The browser smoke test covers both the default copy and a linked game copied later. It removes the test originals before launch. The unit suite also checks preservation of the session path, failed copy rollback, split WBFS and an existing NKit entry.

The window test used an Xvfb desktop with Fluxbox, native Dolphin 2503, an idle PowerPC test program and simulated input hotplug. Verified the OpenGL window was a child of OMNIS, followed resizing, received keyboard focus and exited after the stop confirmation. Physical Wii hardware, commercial gameplay, Flatpak on GNOME and XWayland need separate testing.

# Linux 0.7.0

Run `python3 tests/qt_window.py` and `python3 tests/qt_playback.py` with PyQt6 WebEngine, QtTest, SDL2, RetroArch and the mGBA core. Use `python3 tests/qt_playback.py /path/to/your/homebrew.nds` for DeSmuME. Use an ordinary desktop or QT_QPA_PLATFORM=offscreen. Source checkouts need a C compiler and libc headers.

The native check uses a temporary library and verifies visible game focus, keyboard input, a stopped emulation counter with the pause menu open, a HUD change, continued emulation and a clean exit with a new checkpoint. The separate real_engine test checks resume and switching games. The Linux development run used an offscreen Qt window, Beacon and an idle DS test program. An SDL dummy output exercised DS audio timing. Real speakers, Bluetooth hardware, GPU load, commercial titles and docked handhelds need hardware checks.

## Earlier verification • Linux 0.3.0

From the source directory, run the following with Python 3.10 or later.

```bash
python3 -m unittest discover -s tests
python3 tests/real_engine.py
python3 tests/video.py
python3 tests/browser_smoke.py
python3 tests/ui_fixture.py
python3 tests/handheld.py
python3 tests/full_stack.py
```

The first suite uses the standard library. The engine and framebuffer tests need native RetroArch and the mGBA libretro core. Use OMNIPLAY_CORES to point at a directory containing mgba_libretro.so. The browser scripts need Playwright for Python and chromium on PATH. The full-stack test requires both. Rebuilding extras/Beacon.gba is optional and requires keystone-engine 0.9.2 with python3 extras/build.py.

## Checks performed

- 20 unit/API tests including authenticated loopback access, mock transfers/checksums, a blocked private download destination, process lifecycle, format probes, companion files and review persistence.
- Debian x86-64 headless RetroArch 1.20.0 with mGBA 0.10.5. Two same-name copies in separate paths launched in A–B–A order. Verified new state timestamps and a successful auto-load log. Tests use null video/audio and a timed 120-frame exit.
- Direct mGBA core test checked the actual 240 × 160 game output and simulated 10 frames of D-pad input, moving the player from x=110 to x=130.
- Headless Chromium exercised the launcher, local HTTP API, two simulated pads, TV layout at 1280 × 720, 1280 × 800 and 1920 × 1080, the arcade demo and custom test processes.
- Isolated user install with autostart, browser launch of Beacon through RetroArch, restart from Resume, recovery action, uninstall and retained save file. This exercised install.sh with dependencies provided separately.

## Before calling this hardware-ready

1. Run setup-linux.sh on a fresh target OS. Record package versions and verify a reboot to the launcher. Test standalone Flathub setup and a permitted real HTTPS transfer, including interrupted network and low disk space.
2. On each handheld, verify controller mapping, game focus, audio, sleep/wake, touchscreen, fan behavior and frame pacing on battery and AC. Test a normal checkpoint and reload after reboot.
3. With the game closed, connect USB-C video, select the TV and HDMI audio, verify automatic sizing and test manual override. Repeat after disconnect and reconnect.
4. Pair two physical Bluetooth pads, test the arcade demo, then configure two emulator ports and play a local multiplayer title. Verify the integrated pad does not take a guest slot. Disconnect and reconnect a guest.
5. For each additional engine, record title, region, emulator/core build, firmware, display, performance, pause, clean exit, recovery and multiplayer. No commercial games, standalone engine gameplay, real Bluetooth devices, dock, GPU performance or handheld power profiles were tested here.

## 0.3.0 validation

The Qt shell test uses PyQt6 WebEngine and tests application startup, Settings, the built-in file picker and shutdown. Run QT_QPA_PLATFORM=offscreen python3 tests/qt_window.py for this smoke check.

The release suite includes simulated GitHub metadata and archive downloads, checksum rejection, package verification, a failed swap rollback and a missing-package retry. The stable x86-64 Flathub catalog was queried with Flatpak 1.16.6. All configured IDs appeared. Full package installation, real signed release replacement on customer machines, physical pairing, hotplug and third-party game compatibility still require hardware testing.

## Wii and dual-screen coverage

The 0.4.0 checks cover Dolphin's launch arguments, layout decisions for handheld,
TV and mirrored displays, XWayland coordinate mapping, emulator configuration
restoration, and the Settings forms. The Qt shell and GBA regression suite also
pass in a headless test environment. Physical Wii Remotes, Wii accessories, and
fullscreen placement on an Ally and TV require hardware verification.
