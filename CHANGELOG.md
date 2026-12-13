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
