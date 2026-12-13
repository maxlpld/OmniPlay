#!/usr/bin/env python3
"""OMNIS local console. Qt application. No network listener beyond loopback."""

import argparse, contextlib, json, os, secrets, shutil, signal, subprocess, sys, threading, time, uuid
from pathlib import Path
import hashlib, tempfile, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from engines import (
    SYSTEMS,
    ENGINES,
    INSTALLABLE,
    detect,
    candidates,
    flatpaks,
    resolve,
    launch_command,
    flatpak_environment,
)

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text().strip()
from updates import Updates
from provision import Provision
from devices import bluetooth, browse
import managed, downloads
import platforms as play_settings
from platforms import companions


def can_copy(path):
    p = Path(path)
    if p.suffix.lower() in {
        ".cue",
        ".gdi",
        ".m3u",
        ".rpx",
        ".bin",
        ".xex",
        ".xbe",
        ".pkg",
    }:
        return False
    if re.search(r"\.part\d+\.iso$", p.name, re.I):
        return False
    if p.suffix.lower() == ".wbfs" and any(
        p.with_suffix(ext).exists() for ext in (".wbf1", ".WBF1")
    ):
        return False
    return True


def verified_copy(source, destination, job):
    with source.open("rb") as stream, destination.open("xb") as out:
        before = os.fstat(stream.fileno())
        total = before.st_size
        if not total or total > shutil.disk_usage(destination.parent).free:
            raise ValueError("Check file size and free space in OMNIS storage.")
        expected = hashlib.sha256()
        while chunk := stream.read(4 * 1024**2):
            expected.update(chunk)
            out.write(chunk)
            job["message"] = f"Copying game · {out.tell() * 100 // total}%"
        out.flush()
        os.fsync(out.fileno())
    job["message"] = "Verifying copy…"
    actual = hashlib.sha256()
    with destination.open("rb") as stream:
        while chunk := stream.read(4 * 1024**2):
            actual.update(chunk)
    after = source.stat()
    if (
        before.st_mtime_ns != after.st_mtime_ns
        or before.st_size != after.st_size
        or not os.path.samestat(before, after)
        or actual.digest() != expected.digest()
    ):
        raise ValueError("Copy verification failed. Keep the original and retry.")
    return [after.st_size, after.st_mtime_ns]


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.file = self.path / "library.json"
        self.db = (
            json.loads(self.file.read_text())
            if self.file.exists()
            else {"games": [], "overrides": {}}
        )
        self.index = {(g["path"], g["system"]): g for g in self.db["games"]}
        for g in self.db["games"]:
            if g.get("source"):
                self.index[g["source"], g["system"]] = g
            if g["name"] == Path(g["path"]).stem.replace("_", " "):
                g["name"] = downloads.game_title(g["path"]).replace("_", " ")
        self.db.setdefault("review", [])
        self.db.setdefault("ignored", [])

    def save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.db, indent=2))
        tmp.replace(self.file)

    def game(self, gid):
        return next((g for g in self.db["games"] if g["id"] == gid), None)

    def add(self, path, system="auto", commit=True):
        p = Path(path).expanduser().resolve()
        if not p.is_file():
            raise ValueError("Choose an existing game file.")
        s = detect(p) if system == "auto" else system
        if s not in SYSTEMS:
            raise ValueError("Select the console manually for this file type.")
        if p.suffix.lower() not in SYSTEMS[s][2] + SYSTEMS[s][3]:
            raise ValueError("File extension not supported by this console adapter.")
        existing = self.index.get((str(p), s))
        if existing:
            if existing.get("source") == str(p):
                stats = p.stat()
                if existing.get("source_stat") != [stats.st_size, stats.st_mtime_ns]:
                    raise ValueError(
                        "The original file has changed. Import it under a new filename."
                    )
                if not Path(existing["path"]).is_file():
                    raise ValueError(
                        "The stored file is missing. Keep your original and restore the stored copy."
                    )
            return existing, False
        g = {
            "id": uuid.uuid4().hex,
            "name": downloads.game_title(p).replace("_", " "),
            "path": str(p),
            "system": s,
            "favorite": False,
            "last_played": 0,
            "seconds": 0,
        }
        if p.name.lower() == "eboot.bin":
            g["name"] = (
                p.parents[2] if s == "ps3" and len(p.parents) > 2 else p.parent
            ).name
        self.db["games"].append(g)
        self.index[str(p), s] = g
        if str(p) in self.db["ignored"]:
            self.db["ignored"].remove(str(p))
        if commit:
            self.db["review"] = [r for r in self.db["review"] if r["path"] != str(p)]
            self.save()
        return g, True

    def scan(self, path, system):
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            raise ValueError("Choose an existing folder.")
        files = []
        seen = 0
        added = 0
        ambiguous = []
        skipped = 0
        hidden = set()
        for base, dirs, names in os.walk(p, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".") and not (Path(base) / d).is_symlink()
            )
            for name in sorted(names):
                seen += 1
                if seen > 10000:
                    break
                f = Path(base) / name
                if (
                    name.startswith(".")
                    or f.is_symlink()
                    or not candidates(f)
                    or not f.is_file()
                ):
                    continue
                try:
                    hidden.update(companions(f))
                except OSError:
                    skipped += 1
                    continue
                files.append(f)
            if seen > 10000:
                break
        review = {r["path"]: r for r in self.db["review"]}
        known = {path for path, _ in self.index}
        for f in files:
            if f in hidden or str(f) in known or str(f) in self.db["ignored"]:
                continue
            try:
                platform = detect(f) if system == "auto" else system
                if not platform:
                    if f.suffix.lower() == ".md":
                        continue
                    ambiguous.append(str(f))
                    review[str(f)] = {"path": str(f), "choices": candidates(f)}
                elif platform in candidates(f):
                    _, new = self.add(f, platform, False)
                    added += int(new)
                    review.pop(str(f), None)
            except (OSError, ValueError):
                skipped += 1
        self.db["review"] = list(review.values())
        self.save()
        return dict(
            added=added, ambiguous=ambiguous, truncated=seen > 10000, skipped=skipped
        )


class Console:
    def __init__(self, lib):
        self.lib = lib
        self.lock = lib.lock
        self.proc = None
        self.active = None
        self.started = 0
        self.last_exit = None
        self.provision = Provision(lib.path, lib.db["overrides"])
        self.updates = Updates(lib.path, ROOT, VERSION)
        self.native_ui = False
        self.surface = None
        self.screen = False
        self.window_mode = lib.db.get("window_mode", "desktop")
        self.uninstall_mode = None
        self.app_icon = b""
        self.cover_in_flight = 0
        self.cover_jobs = {}
        self.displays = []
        self.layout_patch = None
        self.window_placement = None
        self.host_id = None
        self.host_helper = None
        self.hosted = False
        self.play_hint = ""
        self.install_key = None
        self.job = {}
        self.managed = False
        self.before = 0
        self.inbox = Path.home() / "Games" / "OmniPlay"
        self.inbox.mkdir(parents=True, exist_ok=True)

    def store_game(self, gid):
        """Publish the new path only after reading back the complete file."""
        with self.lock:
            game = self.lib.game(gid)
            if not game:
                raise ValueError("Game not found.")
            if game.get("source"):
                if not Path(game["path"]).is_file():
                    raise ValueError("Stored game is missing. Keep your original file.")
                return
            if (
                self.active == gid
                or self.job.get("running")
                or self.uninstall_mode
                or (
                    self.updates.asset
                    and self.updates.info["phase"] in ("working", "restart")
                )
            ):
                raise ValueError(
                    "Close the game and let the current task finish first."
                )
            source = Path(game["path"])
            if not can_copy(source) or not source.is_file():
                raise ValueError(
                    "Keep the original game and its companion files together."
                )
            self.job = {"running": True, "copying": gid, "message": "Preparing copy…"}
        try:
            base = self.lib.path / "games" / game["system"]
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
            folder = Path(tempfile.mkdtemp(dir=base, prefix="game-"))
            try:
                target = folder / source.name
                source_stat = verified_copy(source, target, self.job)
                for ext in (
                    ".png",
                    ".jpg",
                    ".webp",
                    ".hero.jpg",
                    ".hero.png",
                    ".hero.webp",
                    ".sav",
                    ".srm",
                    ".dsv",
                ):
                    side = source.with_suffix(ext)
                    if (
                        side.is_file()
                        and not side.is_symlink()
                        and side.stat().st_size <= 32 * 1024**2
                    ):
                        verified_copy(side, target.with_suffix(ext), self.job)
                with self.lock:
                    game.update(
                        source=str(source), source_stat=source_stat, path=str(target)
                    )
                    try:
                        self.lib.save()
                    except Exception:
                        game["path"] = game.pop("source")
                        game.pop("source_stat")
                        raise
                    self.lib.index[str(target), game["system"]] = game
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        finally:
            with self.lock:
                self.job = {}

    def cover(self, game):
        custom = self.lib.path / "covers" / (game["id"] + ".custom")
        if custom.is_file():
            data = custom.read_bytes()
            mime = (
                "image/png"
                if data.startswith(b"\x89PNG")
                else "image/jpeg" if data.startswith(b"\xff\xd8") else "image/webp"
            )
            return 200, data, mime
        for ext, mime in (
            (".png", "image/png"),
            (".jpg", "image/jpeg"),
            (".webp", "image/webp"),
        ):
            cover = Path(game["path"]).with_suffix(ext)
            if (
                cover.is_file()
                and not cover.is_symlink()
                and cover.stat().st_size <= 5 * 1024**2
            ):
                return 200, cover.read_bytes(), mime
        cache = self.lib.path / "covers" / (game["id"] + ".png")
        if cache.is_file():
            return 200, cache.read_bytes(), "image/png"
        if game["system"] not in downloads.BOXART_SYSTEMS:
            return 204, b"", "application/octet-stream"
        gid = game["id"]
        if self.uninstall_mode or self.cover_jobs.get(gid) == "done":
            return 204, b"", "application/octet-stream"
        if gid not in self.cover_jobs and self.cover_in_flight < 3:
            self.cover_in_flight += 1
            request = game.copy()
            self.cover_jobs[gid] = request

            def fetch():
                try:
                    data = downloads.fetch_cover(request)
                    with self.lock:
                        if (
                            data
                            and not self.uninstall_mode
                            and self.cover_jobs.get(gid) is request
                        ):
                            downloads.save_cover(cache, data)
                except (OSError, ValueError):
                    pass
                finally:
                    with self.lock:
                        self.cover_in_flight -= 1
                        if self.cover_jobs.get(gid) is request:
                            self.cover_jobs[gid] = "done"

            threading.Thread(target=fetch, daemon=True).start()
        return 202, b"", "application/octet-stream"

    def download(self, d):
        if self.job.get("running"):
            raise ValueError("A download is already running.")
        self.job = {"running": True, "message": "Connecting…"}

        def run():
            try:
                p = downloads.fetch(d["url"], self.inbox, d.get("sha", ""), self.job)
                with self.lock:
                    if detect(p):
                        self.lib.add(p)
                        msg = "Imported " + p.name
                    else:
                        self.lib.scan(self.inbox, "auto")
                        msg = "Downloaded. Check review queue."
            except Exception as exc:
                msg = "Download failed: " + str(exc)
            with self.lock:
                self.job = {"running": False, "message": msg}

        threading.Thread(target=run, daemon=True).start()

    def route(self, g, available, ds_standalone=None):
        if g.get("runner"):
            return g["runner"]
        if g.get("last_played") or SYSTEMS[g["system"]][1] in self.lib.db["overrides"]:
            return "standalone"
        options = play_settings.settings(self.lib.db.get("play_settings"))
        if (
            g["system"] == "nds"
            and (options["device"] != "pc" or options["layout"] != "auto")
            and not (
                self.native_ui
                and "nds" in available
                and managed.preferences(self.lib.db.get("playback"))["embedded"]
                and not play_settings.layout_plan(options, self.displays)[1]
            )
        ):
            if ds_standalone is None:
                ds_standalone = bool(
                    resolve(
                        "melonds",
                        self.lib.db["overrides"],
                        flatpaks(),
                        self.private_apps(),
                    )[0]
                )
            if ds_standalone:
                return "standalone"
        return "managed" if g["system"] in available else "standalone"

    def reap(self):
        if self.host_helper:
            pipe = self.host_helper.stdout
            events = pipe.read()
            if events:
                self.hosted = events.splitlines()[-1] == b"attached"
            if self.host_helper.poll() is not None:
                self.hosted = False
                pipe.close()
                self.host_helper = None
                self.play_hint = "Using the emulator window. See Last game log."
        if self.window_placement and self.window_placement.poll() is not None:
            if self.window_placement.returncode:
                self.play_hint = (
                    "Move the emulator windows to your displays. See Last game log."
                )
            self.window_placement = None
        if self.proc and self.proc.poll() is not None:
            if self.host_helper:
                self.host_helper.terminate()
                self.host_helper.wait()
                self.host_helper.stdout.close()
                self.host_helper = None
            self.hosted = False
            if self.window_placement:
                with contextlib.suppress(ProcessLookupError):
                    self.window_placement.terminate()
                self.window_placement.wait()
                self.window_placement = None
            if self.layout_patch:
                try:
                    self.layout_patch.restore()
                except (OSError, ValueError) as exc:
                    with (self.lib.path / "game.log").open("a") as log:
                        print("Unable to restore layout preferences:", exc, file=log)
                self.layout_patch = None
            g = self.lib.game(self.active)
            if g:
                g["seconds"] += max(0, int(time.time() - self.started))
                self.lib.save()
            self.last_exit = {
                "id": self.active,
                "code": self.proc.returncode,
                "saved": (
                    managed.checkpoint(self.lib.path, g) > self.before
                    if self.managed and g
                    else None
                ),
            }
            self.proc = None
            self.active = None
            self.surface = None

    def status(self):
        self.reap()
        external = bool(play_settings.active_outputs(self.displays)[1])
        for path in (
            [] if self.displays else Path("/sys/class/drm").glob("card*-*/status")
        ):
            if any(x in path.parent.name for x in ("-HDMI-", "-DP-", "-DVI-", "-VGA-")):
                with contextlib.suppress(OSError):
                    if path.read_text().strip() == "connected":
                        external = True
                        break
        return dict(
            active=self.active,
            displays=self.displays,
            window_mode=self.window_mode,
            integrated=bool(self.surface),
            hosted=self.hosted,
            paused=bool(self.surface and self.surface.paused),
            closing=bool(self.surface and self.surface.closing),
            play_hint=self.play_hint,
            install=self.install_state(),
            update=self.updates.info,
            job=self.job,
            external=external,
            stamp=self.lib.file.stat().st_mtime_ns if self.lib.file.exists() else 0,
        )

    def state(self):
        self.reap()
        available = {
            s: Path(r[1]).stem
            for s in managed.CORES
            if (r := managed.locate(s, self.lib.path))
        }
        games = []
        options = play_settings.settings(self.lib.db.get("play_settings"))
        ds_standalone = False
        if options["device"] != "pc" or options["layout"] != "auto":
            ds_standalone = bool(
                resolve(
                    "melonds", self.lib.db["overrides"], flatpaks(), self.private_apps()
                )[0]
            )
        for g in self.lib.db["games"]:
            route = self.route(g, available, ds_standalone)
            games.append(
                dict(
                    g,
                    copyable=can_copy(g["path"]),
                    missing_copy=bool(
                        g.get("source") and not Path(g["path"]).is_file()
                    ),
                    route=route,
                    backup=route == "managed"
                    and (managed.folder(self.lib.path, g) / "previous.auto").is_file(),
                    resume=route == "managed"
                    and bool(managed.checkpoint(self.lib.path, g)),
                )
            )
        return {
            **self.status(),
            "games": games,
            "review": self.lib.db["review"],
            "inbox": str(self.inbox),
            "job": self.job,
            "cores": available,
            "supported": managed.CORES,
            "profile": self.lib.db.get("profile", "sharp"),
            "play_settings": options,
            "playback": managed.preferences(self.lib.db.get("playback")),
            "key_defaults": managed.CONTROLS,
            "integrated_cores": sorted(managed.SOFTWARE),
            "adapters": {k: v[1] for k, v in SYSTEMS.items()},
            "managed": self.managed,
            "active": self.active,
            "last_exit": self.last_exit,
            "version": VERSION,
            "systems": {k: v[0] for k, v in SYSTEMS.items()},
            "install": self.install_state(),
        }

    def private_apps(self):
        return (
            flatpaks(self.lib.path)
            if (self.lib.path / "engines/flatpak").is_dir()
            else set()
        )

    def engines(self):
        installed = flatpaks()
        private = self.private_apps()
        return [
            {
                "id": k,
                "name": v[0],
                "note": v[5],
                "mode": resolve(k, self.lib.db["overrides"], installed, private)[1],
                "ready": bool(
                    resolve(k, self.lib.db["overrides"], installed, private)[0]
                ),
                "installable": sys.platform.startswith("linux")
                and k in INSTALLABLE
                and bool(shutil.which("flatpak")),
                "custom": self.lib.db["overrides"].get(k, ""),
            }
            for k, v in ENGINES.items()
            if k not in ("xone", "series", "ps5", "switch2", "vita")
        ]

    def play(self, gid, cold=False):
        self.reap()
        if self.job.get("copying") == gid:
            raise ValueError("Wait for the game copy to finish.")
        if self.active:
            raise ValueError(
                "A game is already running. Save and exit it before launching another."
            )
        g = self.lib.game(gid)
        if not g:
            raise ValueError("Game not found.")
        key = SYSTEMS[g["system"]][1]
        p = Path(g["path"])
        if not p.is_file():
            raise ValueError("Game missing. Reconnect its storage.")
        for part in companions(p):
            if not part.is_file():
                raise ValueError("Missing companion: " + part.name)
        if g["system"] in ("xone", "series", "ps5", "switch2", "vita"):
            raise ValueError("Catalog only. No playback adapter in this version.")
        if p.suffix.lower() == ".pkg":
            raise ValueError(
                "Package only. Install in your emulator first, then import the game entry point."
            )
        if g["system"] == "xbox" and p.suffix.lower() == ".xbe":
            raise ValueError("Use an Xbox disc image with xemu.")
        self.managed = (
            self.route(
                g,
                {g["system"]} if managed.locate(g["system"], self.lib.path) else set(),
            )
            == "managed"
        )
        options = play_settings.settings(self.lib.db.get("play_settings"))
        rectangles, patch, env = [], None, None
        surface = None
        extra = {}
        self.play_hint = ""
        prefs = managed.preferences(self.lib.db.get("playback"))
        host = self.host_id if prefs["embedded"] else None
        if self.managed:
            core = managed.locate(g["system"], self.lib.path)
            if not core:
                raise ValueError("Install the original core to access this game.")
            core_name = Path(core[1]).stem.removesuffix("_libretro")
            embed = (
                self.native_ui and prefs["embedded"] and core_name in managed.SOFTWARE
            )
            if (
                embed
                and not managed.BUNDLED_BRIDGE
                and not shutil.which("cc")
                and not managed.bridge_path(self.lib.path, build=False).exists()
            ):
                raise ValueError(
                    "Run the latest one-command installer to enable in-window playback, or turn it off in Settings → Gameplay."
                )
            self.before = managed.checkpoint(self.lib.path, g)
            cmd = managed.plan(
                self.lib.path,
                g,
                self.lib.db.get("profile", "sharp"),
                cold,
                fullscreen=not (embed or host) and self.window_mode == "console",
                prefs=prefs,
                embedded=embed,
            )
            core_file = Path(cmd[-2]).name
            if embed:
                surface = managed.Surface(self.lib.path, cmd, prefs)
                extra["pass_fds"] = (surface.fd,)
            mode = "managed"
            if Path(cmd[0]) == self.lib.path / "engines/native/usr/bin/retroarch":
                profile = self.lib.path / "engines/profiles/retroarch"
                env = {
                    **os.environ,
                    "XDG_CONFIG_HOME": str(profile / "config"),
                    "XDG_DATA_HOME": str(profile / "data"),
                    "XDG_CACHE_HOME": str(profile / "cache"),
                }
        else:
            if key == "azahar" and p.suffix.lower() == ".3ds":
                raise ValueError("Use a compatible decrypted CCI with Azahar.")
            cmd, mode = launch_command(
                key,
                g["path"],
                self.lib.db["overrides"],
                flatpaks(),
                self.lib.path,
                self.private_apps(),
            )
        if self.window_mode == "desktop" or host:
            game_args = ENGINES[key][3] if not self.managed else []
            if game_args and "-f" in game_args:
                cmd.remove("-f")
            if "Dolphin.Display.Fullscreen=True" in cmd:
                cmd[cmd.index("Dolphin.Display.Fullscreen=True")] = (
                    "Dolphin.Display.Fullscreen=False"
                )
        if mode == "private":
            env = flatpak_environment(self.lib.path)
        if g["system"] == "wii":
            cmd[-2:-2] = play_settings.wii_options(options)
        if (
            not self.managed
            and key in ("melonds", "azahar")
            and (
                key == "melonds"
                or options["device"] != "pc"
                or options["layout"] != "auto"
            )
            and mode != "custom"
        ):
            cmd, patch, rectangles, self.play_hint = play_settings.prepare(
                key,
                cmd,
                mode,
                options,
                self.displays,
                self.lib.path,
                self.window_mode == "console" and not host,
            )
            if rectangles and mode == "native":
                env = {**os.environ, "QT_QPA_PLATFORM": "xcb"}
        if surface:
            env = {**(env or os.environ), **surface.env}
        elif host and not rectangles:
            if cmd[0] == "flatpak":
                cmd[2:2] = [
                    "--socket=x11",
                    "--env=QT_QPA_PLATFORM=xcb",
                    "--env=SDL_VIDEODRIVER=x11",
                    "--env=GDK_BACKEND=x11",
                ]
            else:
                env = {
                    **(env or os.environ),
                    "QT_QPA_PLATFORM": "xcb",
                    "SDL_VIDEODRIVER": "x11",
                    "GDK_BACKEND": "x11",
                }
            for flag in ("-fullscreen", "-full-screen"):
                if flag in cmd:
                    cmd.remove(flag)
        try:
            with (self.lib.path / "game.log").open("w") as log:
                print(repr(cmd), file=log, flush=True)
                if self.play_hint:
                    print(self.play_hint, file=log, flush=True)
                self.proc = subprocess.Popen(
                    cmd,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    env=env,
                    **extra,
                )
        except OSError:
            if surface:
                surface.close()
            if patch:
                patch.restore()
            raise
        self.surface = surface
        self.layout_patch = patch
        if host and not surface and not rectangles:
            with (self.lib.path / "game.log").open("a") as log:
                try:
                    self.host_helper = subprocess.Popen(
                        [
                            sys.executable,
                            str(ROOT / "devices.py"),
                            "host",
                            str(self.proc.pid),
                            str(host),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=log,
                        bufsize=0,
                    )
                    os.set_blocking(self.host_helper.stdout.fileno(), False)
                except OSError:
                    self.play_hint = "Using the emulator window."
        if rectangles:
            with (self.lib.path / "game.log").open("a") as log:
                try:
                    self.window_placement = play_settings.place_windows(
                        key, self.proc.pid, rectangles, log
                    )
                except OSError:
                    self.play_hint = "Automatic placement unavailable. Move emulator windows manually."
        g["runner"] = "managed" if self.managed else "standalone"
        if self.managed:
            g["core"] = core_file
        self.active = gid
        self.started = time.time()
        self.last_exit = None
        g["last_played"] = self.started
        self.lib.save()
        return {"active": gid, "mode": mode}

    def session(self, action):
        surface = self.surface
        if not surface or surface.closing or action not in ("pause", "resume", "exit"):
            raise ValueError("No matching in-window session.")
        if action == "pause" and not surface.paused:
            surface.words[4] = 1
            surface.paused = True
            surface.pause_time = time.monotonic()
        elif action in ("resume", "exit"):
            if surface.paused:
                self.started += time.monotonic() - surface.pause_time
            surface.closing = action == "exit"
            surface.words[4] = 2 if surface.closing else 0
            surface.paused = False

    def stop(self):
        self.reap()
        if not self.proc:
            return
        # Never kill an emulator by name: only the process group we launched.
        proc = self.proc
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=4)
        self.reap()

    def install_state(self):
        return self.provision.info

    def blocked(self):
        return (
            self.active
            or self.job.get("running")
            or self.provision.busy()
            or self.updates.info["phase"] in ("working", "restart")
        )

    def device_power(self, action):
        commands = {"sleep": "suspend", "shutdown": "poweroff"}
        if action not in commands:
            raise ValueError("Choose sleep or shutdown.")
        self.reap()
        if self.blocked() or self.uninstall_mode:
            raise ValueError(
                "Save and exit your game and let background tasks finish first."
            )
        result = subprocess.run(
            ["systemctl", "--no-ask-password", commands[action]],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode:
            raise ValueError(
                result.stderr.strip()
                or "Linux could not change the device power state."
            )

    def install(self, key):
        if self.blocked():
            raise ValueError("A task is already running.")
        self.provision.start(key)

    def log(self, name):
        p = self.lib.path / (name + ".log")
        if not p.exists():
            return "No log yet."
        with p.open("rb") as f:
            f.seek(max(0, p.stat().st_size - 16000))
            return f.read().decode(errors="replace")


def handler(console, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, status, data, mime="application/json"):
            if mime == "application/json":
                data = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def valid_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def auth(self):
            return secrets.compare_digest(self.headers.get("X-Omni-Token", ""), token)

        def do_GET(self):
            if not self.valid_host():
                return self.reply(403, {"error": "Invalid host"})
            path = urlsplit(self.path).path
            if path == "/icon.png":
                if console.app_icon:
                    return self.reply(200, console.app_icon, "image/png")
                return self.reply(404, {"error": "Desktop icon unavailable"})
            static = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "application/javascript"),
                "/style.css": ("style.css", "text/css"),
            }
            if path in static:
                f, m = static[path]
                return self.reply(200, (ROOT / "web" / f).read_bytes(), m)
            if not self.auth():
                return self.reply(
                    403, {"error": "Open the original OMNIS launcher URL."}
                )
            try:
                with console.lock:
                    if path == "/api/state":
                        data = console.state()
                    elif path == "/api/status":
                        data = console.status()
                    elif path.startswith("/api/banner/"):
                        g = console.lib.game(path.split("/")[-1])
                        if g:
                            for ext, mime in (
                                (".jpg", "image/jpeg"),
                                (".webp", "image/webp"),
                                (".png", "image/png"),
                            ):
                                banner = Path(g["path"]).with_suffix(".hero" + ext)
                                if (
                                    banner.is_file()
                                    and not banner.is_symlink()
                                    and banner.stat().st_size <= 12 * 1024**2
                                ):
                                    return self.reply(200, banner.read_bytes(), mime)
                        return self.reply(204, b"", "application/octet-stream")
                    elif path.startswith("/api/cover/"):
                        g = console.lib.game(path.split("/")[-1])
                        if g:
                            return self.reply(*console.cover(g))
                        return self.reply(204, b"", "application/octet-stream")
                    elif path == "/api/engines":
                        data = console.engines()
                    elif path in (
                        "/api/log/game",
                        "/api/log/install",
                        "/api/log/update",
                    ):
                        data = {"log": console.log(path.split("/")[-1])}
                    else:
                        return self.reply(404, {"error": "Not found"})
                    self.reply(200, data)
            except Exception as e:
                self.reply(500, {"error": str(e)})

        def do_POST(self):
            if (
                not self.valid_host()
                or not self.auth()
                or self.headers.get("Origin")
                not in (None, f"http://127.0.0.1:{self.server.server_port}")
            ):
                return self.reply(403, {"error": "Unauthorized"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n < 0 or n > 65536:
                    return self.reply(413, {"error": "Request too large"})
                d = json.loads(self.rfile.read(n))
                path = urlsplit(self.path).path
                if path == "/api/browse":
                    return self.reply(200, browse(d))
                if path == "/api/bluetooth":
                    return self.reply(200, bluetooth(d))
                if path == "/api/store":
                    console.store_game(d["id"])
                    return self.reply(200, {"stored": True})
                with console.lock:
                    lib = console.lib
                    console.reap()
                    result = {}
                    if (
                        path in ("/api/play", "/api/download")
                        and console.updates.info["phase"] in ("working", "restart")
                        and console.updates.asset
                    ):
                        raise ValueError("Update in progress.")
                    if path == "/api/set-cover":
                        game = lib.game(d["id"])
                        if not game:
                            raise ValueError("Game not found.")
                        image = Path(d["path"]).expanduser()
                        if not image.is_file() or image.stat().st_size > 5 * 1024**2:
                            raise ValueError("Choose a cover under 5 MiB.")
                        with image.open("rb") as stream:
                            data = stream.read(5 * 1024**2 + 1)
                        if len(data) > 5 * 1024**2 or not (
                            data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
                            or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
                        ):
                            raise ValueError("Choose a PNG, JPEG or WebP cover.")
                        downloads.save_cover(
                            lib.path / "covers" / (game["id"] + ".custom"), data
                        )
                    elif path == "/api/import":
                        g, new = lib.add(d["path"], d.get("system", "auto"))
                        result = {"game": g, "added": new}
                    elif path == "/api/scan":
                        result = lib.scan(d["path"], d.get("system", "auto"))
                    elif path == "/api/play":
                        result = console.play(d["id"], bool(d.get("cold")))
                    elif path == "/api/beacon":
                        result = {"game": lib.add(ROOT / "extras" / "Beacon.gba")[0]}
                    elif path == "/api/inbox":
                        result = lib.scan(console.inbox, "auto")
                    elif path == "/api/download":
                        console.download(d)
                    elif path == "/api/dismiss":
                        lib.db["ignored"].append(d["path"])
                        lib.db["review"] = [
                            r for r in lib.db["review"] if r["path"] != d["path"]
                        ]
                        lib.save()
                    elif path == "/api/window-mode":
                        if d.get("mode") not in ("desktop", "console"):
                            raise ValueError("Choose a window mode.")
                        console.window_mode = lib.db["window_mode"] = d["mode"]
                        lib.save()
                    elif path == "/api/session":
                        if not console.active or d.get("id") != console.active:
                            raise ValueError("Game changed.")
                        console.session(d.get("action"))
                    elif path == "/api/playback":
                        prefs = managed.preferences(d)
                        lib.db["playback"] = prefs
                        lib.save()
                        if console.surface:
                            console.surface.words[7] = prefs["volume"]
                    elif path == "/api/live-layout":
                        if not console.surface or not console.surface.paused:
                            raise ValueError("Pause the game first.")
                        opts = play_settings.settings(lib.db.get("play_settings"))
                        lib.db["play_settings"] = play_settings.settings(
                            {**opts, "ratio": float(d["ratio"]), "layout": d["layout"]}
                        )
                        lib.save()
                    elif path == "/api/play-settings":
                        if console.active:
                            raise ValueError(
                                "Close the current game before changing these settings."
                            )
                        lib.db["play_settings"] = play_settings.settings(d)
                        lib.save()
                    elif path == "/api/profile":
                        if d["value"] not in ["soft", "sharp", "pixel"]:
                            raise ValueError("Unknown profile.")
                        lib.db["profile"] = d["value"]
                        lib.save()
                    elif path == "/api/recover":
                        g = lib.game(d["id"])
                        if not g or console.active:
                            raise ValueError("Close the running game first.")
                        base = managed.folder(lib.path, g)
                        prev = base / "previous.auto"
                        if not prev.is_file() or not prev.stat().st_size:
                            raise ValueError("Backup missing.")
                        current = (
                            base / "states" / (Path(g["path"]).stem + ".state.auto")
                        )
                        tmp = base / "restore.tmp"
                        shutil.copyfile(prev, tmp)
                        if current.exists():
                            shutil.copyfile(current, base / "before-restore.auto")
                        tmp.replace(current)
                    elif path == "/api/runner":
                        g = lib.game(d["id"])
                        if (
                            not g
                            or console.active == d["id"]
                            or d["runner"] not in ["standalone", "managed"]
                        ):
                            raise ValueError("Cannot change runner now.")
                        g["runner"] = d["runner"]
                        lib.save()
                    elif path == "/api/display":
                        console.screen = True
                    elif path == "/api/emulator-launchers":
                        from devices import (
                            hide_emulator_launchers,
                            restore_emulator_launchers,
                        )

                        if d.get("hide") is True:
                            result = {"hidden": hide_emulator_launchers()}
                        else:
                            restore_emulator_launchers()
                    elif path == "/api/uninstall":
                        if (
                            console.blocked()
                            or ROOT != Path.home() / ".local/share/omniplay-app"
                        ):
                            raise ValueError(
                                "Close games and finish background tasks before uninstalling the installed app."
                            )
                        if d.get("mode") not in ("keep", "all"):
                            raise ValueError("Choose what to uninstall.")
                        console.uninstall_mode = d["mode"]
                    elif path == "/api/update":
                        if console.blocked():
                            raise ValueError("Wait for the current task to finish.")
                        console.updates.begin(d.get("install") is True)
                    elif path == "/api/stop":
                        console.stop()
                    elif path == "/api/install":
                        console.install(d["id"])
                    elif path == "/api/power":
                        console.device_power(d.get("action"))
                    elif path == "/api/quit":
                        if console.blocked():
                            raise ValueError(
                                "Close the running game and wait for installations before quitting."
                            )
                        threading.Thread(
                            target=self.server.shutdown, daemon=True
                        ).start()
                    elif path == "/api/override":
                        k = d["id"]
                        p = d["path"].strip()
                        if k not in ENGINES:
                            raise ValueError("Unknown engine")
                        if p:
                            fp = Path(p).expanduser().resolve()
                            if not fp.is_file() or not os.access(fp, os.X_OK):
                                raise ValueError("Choose an executable file.")
                            lib.db["overrides"][k] = str(fp)
                        else:
                            lib.db["overrides"].pop(k, None)
                        lib.save()
                    elif path in ("/api/favorite", "/api/remove", "/api/rename"):
                        g = lib.game(d["id"])
                        if not g:
                            raise ValueError("Game not found")
                        if path == "/api/favorite":
                            g["favorite"] = not g["favorite"]
                        elif path == "/api/rename":
                            name = d["name"].strip()
                            if not name or len(name) > 200:
                                raise ValueError("Name must be 1–200 characters")
                            g["name"] = name
                            console.cover_jobs.pop(g["id"], None)
                        else:
                            if (
                                console.active == g["id"]
                                or console.job.get("copying") == g["id"]
                            ):
                                raise ValueError("Exit the game first.")
                            if g.get("source"):
                                lib.index.pop((g["source"], g["system"]), None)
                                lib.db["ignored"].append(g["source"])
                            lib.db["ignored"].append(g["path"])
                            lib.db["games"].remove(g)
                            lib.index.pop((g["path"], g["system"]), None)
                        lib.save()
                    else:
                        return self.reply(404, {"error": "Not found"})
                    self.reply(200, result)
            except (
                ValueError,
                KeyError,
                TypeError,
                OSError,
                subprocess.SubprocessError,
            ) as e:
                self.reply(400, {"error": str(e)})

    return Handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default=str(Path.home() / ".local/share/omniplay"))
    p.add_argument("--no-browser", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--console", action="store_true")
    mode.add_argument("--desktop", action="store_true")
    p.add_argument("--uninstall", action="store_true")
    p.add_argument("--remove-data", action="store_true")
    p.add_argument("--port", type=int, default=0)
    a = p.parse_args()
    if a.uninstall:
        from devices import uninstall

        try:
            uninstall(ROOT, "all" if a.remove_data else "keep")
        except (ValueError, OSError) as error:
            sys.exit(str(error))
        return
    lib = Library(a.data)
    # One launcher per library prevents concurrent writes and conflicting games.
    import fcntl

    lock = (lib.path / "instance.lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(
            "OMNIS already running for this library. Return to its existing window."
        )
    c = Console(lib)
    if a.console or a.desktop:
        c.window_mode = "console" if a.console else "desktop"
    if not lib.db.get("skip_inbox"):
        lib.scan(c.inbox, "auto")
    token = secrets.token_urlsafe(32)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(c, token))
    url = f"http://127.0.0.1:{server.server_port}/#{token}"
    if not a.no_browser:
        import shell

        if ROOT == Path.home() / ".local/share/omniplay-app":
            from devices import hide_emulator_launchers, migrate_desktop_entry

            with contextlib.suppress(OSError):
                hide_emulator_launchers()
                migrate_desktop_entry()
        if (ROOT / ".provision").exists() and not c.provision.marker.exists():
            c.install("defaults")
        c.updates.begin()
        return shell.run(server, c, url, c.window_mode == "console")
    print(f"OMNIS {VERSION}\nOpen: {url}", flush=True)

    def terminate(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        # Do not forcibly close a running game on launcher shutdown.
        if c.proc and c.proc.poll() is None:
            print("Game left running; close it normally to preserve saves.")


if __name__ == "__main__":
    main()
