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
from provision import ensure_switch2, switch2_path, Provision, prepare_bios, checklist, import_system, setup_console
from devices import bluetooth, browse, confined_player, PrivateBrowser, spawn_session
import managed, downloads, engines
import platforms as play_settings
from platforms import companions, game_files


def identity(p):
    s = p.lstat()
    if not p.is_file() or p.resolve() != p:
        raise ValueError("Select a regular file without symbolic links.")
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(4 << 20):
            value.update(chunk)
    return value.hexdigest()


def sync_folder(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Skipped(ValueError):
    pass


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
            if out.tell() + len(chunk) > total:
                raise ValueError("Source changed during copy.")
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
        self.path = Path(path).resolve()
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
        if "players" not in self.db:
            self.db["players"] = [
                {"id": "owner", "name": "Player 1", "avatar": "ocean"}
            ]
            for game in self.db["games"]:
                if game.get("last_played") or game.get("runner") == "standalone":
                    game["legacy"] = True
        self.db.setdefault("player", "owner")
        self.db.setdefault("retained", {})

    def save(self):
        tmp = self.file.with_suffix(".tmp")
        with tmp.open("w") as file:
            json.dump(self.db, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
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

    def scan(self, path, system, ingest):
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
                if not d.startswith(".")
                and (Path(base) / d) != Path.home() / "Games/OmniPlay/BIOS"
                and not (Path(base) / d).is_symlink()
                and (Path(base) / d) != self.path
            )
            for name in sorted(names):
                seen += 1
                if seen > 10000:
                    break
                f = Path(base) / name
                if (
                    name.startswith(".")
                    or f.is_symlink()
                    or not (candidates(f) or downloads.archive(f))
                    or f.is_relative_to(self.path)
                    or not f.is_file()
                ):
                    continue
                try:
                    hidden.update(companions(f))
                except (OSError, ValueError):
                    skipped += 1
                    continue
                files.append(f)
            if seen > 10000:
                break
        with self.lock:
            known = {path for path, _ in self.index}
        reason = ""
        for f in files:
            if f in hidden or str(f) in known or str(f) in self.db["ignored"]:
                continue
            try:
                platform = detect(f) if system == "auto" else system
                if downloads.archive(f):
                    added += int(ingest(f, system)[1])
                elif not platform:
                    if f.suffix.lower() == ".md":
                        continue
                    ambiguous.append(str(f))
                    with self.lock:
                        if all(r["path"] != str(f) for r in self.db["review"]):
                            self.db["review"].append(
                                {"path": str(f), "choices": candidates(f)}
                            )
                elif platform in candidates(f):
                    _, new = ingest(f, platform)
                    added += int(new)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                reason = str(exc)
                skipped += 1
        with self.lock:
            self.save()
        return dict(
            added=added,
            ambiguous=ambiguous,
            truncated=seen > 10000,
            skipped=skipped,
            reason=reason,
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
        self.browser = None
        self.managed = False
        self.before = 0
        self.launch_player = None
        self.steam_games = {}
        self.steam_account = None
        if lib.db.get("steam"):
            self.sync_steam()
        self.inbox = Path.home() / "Games" / "OmniPlay"
        self.inbox.mkdir(parents=True, exist_ok=True)

    def ask(self, kind, source, message, actions):
        event = threading.Event()
        with self.lock:
            self.answer = None
            self.waiter = event
            self.job["prompt"] = dict(
                token=secrets.token_urlsafe(24),
                kind=kind,
                path=str(source),
                message=message,
                actions=actions,
            )
        event.wait(1800)
        with self.lock:
            self.job.pop("prompt", None)
            return self.answer or actions[0]

    def decide(self, d):
        with self.lock:
            prompt = self.job.get("prompt")
            if (
                not prompt
                or prompt["token"] != d["token"]
                or d["action"] not in prompt["actions"]
            ):
                raise ValueError("This question has expired.")
            self.answer = d["action"]
            self.job.pop("prompt")
            self.waiter.set()

    def disposable(self, source):
        if (
            source.is_relative_to(self.lib.path)
            or source.is_relative_to(ROOT)
            or not can_copy(source)
            or source.suffix.lower() == ".md"
            or source.stat().st_nlink != 1
        ):
            return False
        for g in self.lib.db["games"]:
            p = Path(g["path"])
            if p == source:
                return False
            if p.is_file() and p.suffix.lower() in (".m3u", ".cue", ".gdi"):
                try:
                    if source in game_files(p):
                        return False
                except (ValueError, OSError):
                    return False
        return True

    def erase(self, source, snapshot, game=None, checksum=None):
        target = Path(game["path"]) if game else None
        if (
            self.ask(
                "erase",
                source,
                "Permanently delete this original file? This bypasses Trash and cannot be undone.",
                ["keep", "erase"],
            )
            != "erase"
        ):
            return False
        if target:
            self.job["message"] = "Verifying the stored game again…"
            target_snapshot = identity(target)
            if digest(target) != checksum:
                raise ValueError("Stored game changed. Original kept.")
        with self.lock:
            if (
                not self.disposable(source)
                or identity(source) != snapshot
                or (
                    game
                    and (
                        self.lib.game(game["id"]) is not game
                        or game["path"] != str(target)
                        or identity(target) != target_snapshot
                    )
                )
            ):
                raise ValueError("File or library changed. Nothing deleted.")
            source.unlink()
        return True

    def ingest(self, path, system="auto", *, store=None, quarantine=None):
        source = Path(path).expanduser().absolute()
        snapshot = identity(source)
        packed = downloads.archive(source)
        if not packed and not candidates(source):
            raise ValueError("Choose a supported game or archive.")
        if quarantine and (
            source.parent != quarantine
            or not downloads.valid_name(source.name)
            or source.name.startswith(".")
            or source.stat().st_nlink != 1
            or not can_copy(source)
        ):
            raise ValueError("Only complete, single-file downloads are supported.")
        if source.is_relative_to(self.lib.path) and not quarantine:
            raise ValueError("Choose the original game outside OMNIS storage.")
        if not snapshot[2]:
            raise ValueError("Empty file.")
        if store and (store.get("source") or not can_copy(source)):
            raise ValueError("This game cannot be copied individually.")
        with self.lock:
            if not store:
                for (p, s), g in self.lib.index.items():
                    if p == str(source) and (system == "auto" or system == s):
                        return self.lib.add(source, s)
        self.job["file"] = source.name
        base = self.lib.path / "games"
        base.mkdir(mode=0o700, exist_ok=True)
        if base.resolve() != base:
            raise ValueError("Unsafe game storage path.")
        base.chmod(0o700)
        alerts = []

        def check(file, label):
            warning = downloads.scan(file, self.job)
            with file.open("rb") as f:
                if (
                    f.read(4).startswith(
                        (b"MZ", b"\x7fELF", b"#!", b"PK\x03\x04", b"7z\xbc\xaf")
                    )
                    and not downloads.archive(file)
                    and file.suffix.lower() != ".vpk"
                ):
                    warning = (
                        "Unexpected executable, script or archive header. " + warning
                    )
            if warning:
                message = label + " · " + warning
                raise Skipped("Import blocked · " + message)

        copy = packed or can_copy(source)
        with tempfile.TemporaryDirectory(dir=base, prefix=".checking-") as work:
            folder = Path(work) / "title"
            folder.mkdir(mode=0o700)
            if packed:
                container = Path(work) / source.name
                verified_copy(source, container, self.job)
                check(container, "Archive")
                self.job["message"] = "Inspecting archive…"
                try:
                    entry, count = downloads.inspect_archive(container)
                    if (
                        not can_copy(folder / entry[1])
                        or not downloads.valid_name(entry[1])
                        or entry[1].startswith(".")
                    ):
                        raise ValueError("This title requires separate game files.")
                    if count > 1:
                        raise Skipped("Import blocked · Choose an archive containing only the game.")
                    self.job["message"] = "Extracting in isolation…"
                    candidate = downloads.extract(container, entry, folder)
                except Skipped:
                    raise
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    raise Skipped("Extraction blocked. " + str(exc)) from exc
                check(candidate, "Extracted game")
            elif copy:
                candidate = folder / source.name
                verified_copy(source, candidate, self.job)
                check(candidate, "Game")
                for ext in (
                    ()
                    if quarantine
                    else (
                        ".sav",
                        ".srm",
                        ".dsv",
                        ".png",
                        ".jpg",
                        ".webp",
                        ".hero.jpg",
                        ".hero.png",
                        ".hero.webp",
                    )
                ):
                    side = source.with_suffix(ext)
                    if (
                        side.is_file()
                        and not side.is_symlink()
                        and 0 < side.stat().st_size <= 32 << 20
                    ):
                        dest = candidate.with_suffix(ext)
                        verified_copy(side, dest, self.job)
                        check(dest, side.name)
            else:
                candidate = source
                parts = game_files(source)
                marks = [identity(part) for part in parts]
                for part in parts:
                    check(part, part.name)
                if [identity(part) for part in parts] != marks:
                    raise ValueError("Game files changed during the scan.")
            if identity(source) != snapshot:
                raise ValueError("Original changed during import.")
            if system == "auto":
                system = detect(candidate) or (detect(source) if not packed else None)
                if not system:
                    system = self.ask(
                        "system",
                        source,
                        "Choose the console for " + candidate.name,
                        ["skip", *candidates(candidate)],
                    )
                    if system == "skip":
                        raise Skipped("Import cancelled.")
            if system not in candidates(candidate):
                raise ValueError("Unsupported console for this game.")
            if system == "switch2" and candidate.suffix.lower() == ".nup":
                play_settings.check_nup(candidate)
            checksum = None
            saved = None
            if copy:
                self.job["message"] = "Verifying game…"
                checksum = digest(candidate)
                if not store:
                    saved = self.lib.db["retained"].get(system + ":" + checksum)
                    if saved:
                        filename = saved["filename"]
                        if (
                            not downloads.valid_name(filename)
                            or Path(filename).name != filename
                            or Path(filename).suffix.lower() != candidate.suffix.lower()
                        ):
                            raise ValueError(
                                "Restore this game using its original file format."
                            )
                        if filename != candidate.name:
                            candidate = candidate.rename(folder / filename)
                final = base / ("game-" + uuid.uuid4().hex)
                sync_folder(folder)
                folder.rename(final)
                candidate = final / candidate.name
            with self.lock:
                prior_review = self.lib.db["review"][:]
                prior_ignored = self.lib.db["ignored"][:]
                previous = dict(store) if store else None
                game = None
                new = False
                try:
                    if copy:
                        sync_folder(base)
                    if identity(source) != snapshot:
                        raise ValueError("Original changed during import.")
                    if store:
                        game = store
                        game["path"] = str(candidate)
                    else:
                        game, new = self.lib.add(candidate, system, False)
                        if not new:
                            raise ValueError("Already imported.")
                    if copy:
                        game.update(
                            source=str(source),
                            source_stat=list(snapshot[2:4]),
                            sha256=checksum,
                        )
                        if saved:
                            game.update(saved["metadata"])
                            del self.lib.db["retained"][system + ":" + checksum]
                        elif not store:
                            game["save_key"] = game["id"][:24]
                    else:
                        game["linked_files"] = {
                            str(p): list(m) for p, m in zip(parts, marks)
                        }
                    game["scan_warnings"] = alerts
                    if copy:
                        game["verified_file"] = list(identity(candidate))
                    if quarantine:
                        game["web_download"] = True
                    self.lib.db["review"] = [
                        r for r in prior_review if r["path"] != str(source)
                    ]
                    self.lib.db["ignored"] = [
                        p for p in prior_ignored if p != str(source)
                    ]
                    self.lib.save()
                except Exception:
                    if saved:
                        self.lib.db["retained"][system + ":" + checksum] = saved
                    if new:
                        self.lib.db["games"].remove(game)
                        self.lib.index.pop((str(candidate), system), None)
                    if store:
                        store.clear()
                        store.update(previous)
                    self.lib.db.update(review=prior_review, ignored=prior_ignored)
                    if copy:
                        shutil.rmtree(final, ignore_errors=True)
                    raise
                self.lib.index[str(candidate), system] = game
                self.lib.index[str(source), system] = game
                ask = self.job.get("ask_original") and not quarantine and copy and self.disposable(source)
            if ask:
                sync_folder(self.lib.path)
                self.job["message"] = "Game stored in OMNIS"
                if (
                    self.ask(
                        "stored",
                        source,
                        "Copy verified and saved in OMNIS. Keep the original file?",
                        ["keep", "delete"],
                    )
                    == "delete"
                ):
                    self.erase(source, snapshot, game, checksum)
            return game, new

    @property
    def player(self):
        return self.lib.db["player"]

    def validate_player(self, player):
        for entry in self.lib.db["players"]:
            if entry["id"] == player:
                return entry
        raise ValueError("Choose a player before starting.")

    def progress(self, g, player=None):
        player = player or self.player
        if player == "owner":
            return g
        return g.setdefault("progress", {}).setdefault(
            player, dict(seconds=0, last_played=0)
        )

    def edit_player(self, data):
        if self.blocked():
            raise ValueError("Finish the current session first.")
        players = self.lib.db["players"]
        if data.get("select"):
            self.validate_player(data["select"])
            self.lib.db["player"] = data["select"]
            self.lib.save()
            return {}
        name = data["name"].strip()
        if not 1 <= len(name) <= 24 or not name.isprintable():
            raise ValueError("Choose a name of 1–24 characters.")
        if any(
            u["name"].casefold() == name.casefold() and u["id"] != data.get("id")
            for u in players
        ):
            raise ValueError("That name is already in use.")
        if data.get("id"):
            entry = self.validate_player(data["id"])
        else:
            if len(players) >= 12:
                raise ValueError("This console already has 12 players.")
            entry = {"id": uuid.uuid4().hex}
        avatar = data["avatar"]
        if data.get("picture"):
            image = Path(data["picture"]).expanduser().absolute()
            if identity(image)[2] > 5 << 20:
                raise ValueError("Choose a picture under 5 MiB.")
            with image.open("rb") as stream:
                raw = stream.read((5 << 20) + 1)
            if not (
                raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
                or (raw.startswith(b"RIFF") and raw[8:12] == b"WEBP")
            ):
                raise ValueError("Choose a PNG, JPEG or WebP picture.")
            downloads.save_cover(self.lib.path / "avatars" / entry["id"], raw)
            avatar = "photo"
        elif avatar not in (
            "ocean",
            "ember",
            "forest",
            "lilac",
            "ice",
            "rose",
        ) and not (avatar == "photo" and entry.get("avatar") == "photo"):
            raise ValueError("Choose a picture.")
        entry.update(name=name, avatar=avatar)
        if not data.get("id"):
            players.append(entry)
        self.lib.save()
        return entry

    def game_size(self, g):
        try:
            return sum(f.stat().st_size for f in game_files(Path(g["path"])))
        except (OSError, ValueError):
            return None

    def save_dirs(self, g):
        return [
            managed.folder(self.lib.path, g, u["id"]) for u in self.lib.db["players"]
        ]

    def save_bytes(self, g):
        size = 0
        for folder in self.save_dirs(g):
            for base, _, names in os.walk(folder):
                for name in names:
                    with contextlib.suppress(OSError):
                        size += (Path(base) / name).lstat().st_size
        return size

    def retained_game(self, token):
        item = self.lib.db["retained"][token]
        return dict(item["metadata"], path=item["filename"], system=token.split(":")[0])

    def forget_saves(self, token):
        db = self.lib.db
        if self.blocked() or self.uninstall_mode or token not in db["retained"]:
            raise ValueError("Saves unavailable or in use.")
        game = self.retained_game(token)
        paths = self.save_dirs(game)
        if any(managed.folder(self.lib.path, g) == paths[0] for g in db["games"]):
            raise ValueError("These saves are still in use.")
        old = db["retained"].pop(token)
        moved = []
        try:
            for path in paths:
                if path.exists():
                    if path.is_mount():
                        raise ValueError("Unexpected mounted save folder.")
                    dst = self.lib.path / (".removing-" + uuid.uuid4().hex)
                    path.rename(dst)
                    moved.append((path, dst))
            self.lib.save()
        except Exception:
            db["retained"][token] = old
            for path, dst in reversed(moved):
                dst.rename(path)
            raise
        for _, dst in moved:
            shutil.rmtree(dst)

    def storage(self):
        usage = shutil.disk_usage(self.lib.path)
        rows = []
        for g in self.lib.db["games"]:
            rows.append(
                dict(id=g["id"], size=self.game_size(g), saves=self.save_bytes(g))
            )
        return dict(
            total=usage.total,
            free=usage.free,
            rows=rows,
            retained=[
                dict(
                    token=k,
                    name=v["filename"],
                    size=self.save_bytes(self.retained_game(k)),
                )
                for k, v in self.lib.db["retained"].items()
            ],
        )

    def remove_game(self, g, mode, *, detected=False):
        """Remove a registered title. AV cleanup can only retain progress."""
        if detected and mode != "keep":
            raise ValueError("Invalid cleanup mode.")
        lib = self.lib
        if (
            self.active
            or self.browser
            or (self.job.get("running") and not detected)
            or self.uninstall_mode
        ):
            raise ValueError("Finish the current session first.")
        if mode not in ("unlink", "keep", "all"):
            raise ValueError("Choose how to remove the game.")
        owned = bool(g.get("source"))
        if owned != (mode != "unlink"):
            raise ValueError(
                "Only OMNIS copies can be deleted. Linked files stay on disk."
            )
        import copy

        db = lib.db
        before = copy.deepcopy(db)
        moving = []
        p = Path(g["path"])
        if owned:
            folder = p.parent
            if (
                folder.parent != lib.path / "games"
                or not re.fullmatch("game-[0-9a-f]{32}", folder.name)
                or folder.resolve() != folder
                or folder.is_mount()
                or p.is_symlink()
                or any(
                    other is not g and Path(other["path"]).is_relative_to(folder)
                    for other in db["games"]
                )
            ):
                raise ValueError("Unexpected game location. Nothing deleted.")
            key = managed.folder(lib.path, g).name
            if any(
                other is not g and managed.folder(lib.path, other).name == key
                for other in db["games"]
            ):
                raise ValueError("This game shares a save folder. Nothing deleted.")
            if folder.exists():
                moving.append(folder)
            if mode == "all":
                moving.extend(d for d in self.save_dirs(g) if d.exists())
            elif not g.get("sha256"):
                raise ValueError("Choose Check files before removing this game.")
        moved = []
        try:
            if owned and mode == "keep":
                token = g["system"] + ":" + g["sha256"]
                if token in db["retained"]:
                    raise ValueError("A copy of this game's saves is already retained.")
                meta = {
                    k: g[k]
                    for k in (
                        "runner",
                        "core",
                        "legacy",
                        "seconds",
                        "last_played",
                        "progress",
                        "favorite",
                    )
                    if k in g
                }
                meta["save_key"] = key
                db["retained"][token] = dict(filename=p.name, metadata=meta)
                for ext in (".sav", ".srm", ".dsv"):
                    side = p.with_suffix(ext)
                    if side.is_file() and not side.is_symlink():
                        dest = managed.folder(lib.path, g) / "originals" / side.name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        if dest.parent.resolve() != dest.parent:
                            raise ValueError(
                                "A previous save backup exists. Nothing deleted."
                            )
                        if dest.exists():
                            dest = dest.with_name(uuid.uuid4().hex + ext)
                        side.rename(dest)
                        moved.append((side, dest))
            for path in moving:
                if path.is_mount() or path.resolve() != path:
                    raise ValueError("Unsafe storage location.")
                trash = lib.path / (".removing-" + uuid.uuid4().hex)
                path.rename(trash)
                moved.append((path, trash))
            db["games"].remove(g)
            db["ignored"].extend([g["path"]] + ([g["source"]] if owned else []))
            lib.save()
        except Exception:
            for src, dst in reversed(moved):
                dst.rename(src)
            db.clear()
            db.update(before)
            lib.index = {
                (v, g["system"]): g
                for g in db["games"]
                for v in (g["path"], g.get("source"))
                if v
            }
            raise
        lib.index = {k: v for k, v in lib.index.items() if v is not g}
        self.cover_jobs.pop(g["id"], None)
        for src, trash in moved:
            if src in moving:
                shutil.rmtree(trash)
        for ext in (".png", ".custom"):
            (lib.path / "covers" / (g["id"] + ext)).unlink(missing_ok=True)

    def sync_steam(self):
        root, account = engines.steam_client()
        self.steam_games = {}
        self.steam_account = None
        db = self.lib.db
        if not account or account["id"] != db.get("steam"):
            return
        self.steam_account = account
        self.steam_root = root
        games = {k: dict(v) for k, v in db.get("steam_owned", {}).items()}
        for aid, entry in engines.steam_installs(root).items():
            games.setdefault(aid, {"seconds": 0}).update(entry)
        for aid, item in games.items():
            gid = "steam-" + aid
            self.steam_games[gid] = dict(
                item,
                id=gid,
                system="steam",
                route="steam",
                path="",
                favorite=aid in db.get("steam_favorites", []),
            )

    def steam_connect(self, d):
        root, account = engines.steam_client()
        if not account:
            raise ValueError("Open Steam, sign in and try again.")
        uid = account["id"]
        owned = engines.steam_owned(uid, d["key"]) if d.get("key") else None
        with self.lock:
            if self.active or self.browser or self.job.get("running"):
                raise ValueError("Finish the current session first.")
            if engines.steam_client()[1] != account:
                raise ValueError("Steam account changed. Try again.")
            db = self.lib.db
            if db.get("steam") != uid:
                db.pop("steam_owned", None)
                db.pop("steam_favorites", None)
            if owned is not None:
                db["steam_owned"] = owned
            db["steam"] = uid
            self.sync_steam()
            self.lib.save()
            return dict(count=len(self.steam_games))

    def steam_action(self, gid, action, player=None):
        game = self.steam_games.get(gid)
        root, account = engines.steam_client()
        if not game or not account or account["id"] != self.lib.db.get("steam"):
            raise ValueError("Reconnect your Steam account in Settings.")
        if action == "play":
            action = "run" if game["installed"] else "install"
        elif action != "uninstall" or not game["installed"]:
            raise ValueError("Refresh Steam in Settings.")
        engines.steam_open(account["client"], gid[6:], action)
        if player:
            self.lib.db["player"] = player
            game["last_played"] = time.time()
            self.lib.save()
        return dict(steam=action)

    def open_browser(self, url=None):
        with self.lock:
            if not self.native_ui or self.blocked() or self.uninstall_mode:
                raise ValueError(
                    "Open Brave in the desktop app after closing games and finishing tasks."
                )
            self.browser = PrivateBrowser(self.lib.path, url)

    def close_browser(self, check):
        with self.lock:
            browser = self.browser
            if not browser:
                return
            status = browser.stop()
            self.browser = None
            if check:
                if status:
                    browser.temp.cleanup()
                    raise ValueError(
                        "Browser stopped unexpectedly. Download discarded."
                    )
                try:
                    return self.start_import("brave", {}, browser.temp)
                except Exception:
                    browser.temp.cleanup()
                    raise
            browser.temp.cleanup()

    def browser_file(self, folder):
        files = []
        for index, p in enumerate(folder.iterdir()):
            if index >= 128:
                raise ValueError("Too many downloads. Download one game per session.")
            if (
                not p.is_symlink()
                and p.is_file()
                and p.stat().st_nlink == 1
                and p.stat().st_size
                and downloads.valid_name(p.name)
                and not p.name.startswith(".")
                and (candidates(p) or downloads.archive(p))
                and can_copy(p)
            ):
                files.append(p.name)
        if not files:
            raise ValueError(
                "No complete game or supported archive found. Temporary files discarded."
            )
        choice = self.ask(
            "download",
            "Brave",
            "Choose one file to scan. All other temporary downloads will be discarded.",
            ["skip", *sorted(files)],
        )
        if choice not in files:
            raise Skipped("Temporary downloads discarded.")
        return folder / choice

    def recheck(self, g):
        p = Path(g["path"])
        files = game_files(p)
        marks = {str(f): list(identity(f)) for f in files}
        if g.get("source") and len(files) != 1:
            raise ValueError("Unexpected game companions. Restore the original single-file game.")
        alerts = []
        detected = False
        for f in files:
            self.job["file"] = f.name
            warning = downloads.scan(f, self.job)
            if warning:
                alerts.append(f.name + " · " + warning)
                detected |= isinstance(warning, downloads.Detection) and f == p
        checksum = digest(p) if g.get("source") else None
        if g.get("sha256") and checksum != g["sha256"]:
            alerts.append("Stored game checksum changed. Restore a trusted copy.")
        if marks != {str(f): list(identity(f)) for f in game_files(p)}:
            detected = False
            alerts.append("File changed during verification.")
        with self.lock:
            if alerts:
                g["scan_warnings"] = alerts
                g["scan_blocked"] = True
            else:
                g["scan_warnings"] = []
                g.pop("scan_blocked", None)
                if checksum:
                    g.update(sha256=checksum, verified_file=marks[str(p)])
                else:
                    g["linked_files"] = marks
            self.lib.save()
            if detected and g.get("source") and g.get("sha256") and not self.active:
                if list(identity(p)) == marks[str(p)] and self.lib.game(g["id"]) is g:
                    self.remove_game(g, "keep", detected=True)
                    return "Playback blocked · Infected OMNIS copy removed. Saves retained."
        return "Playback blocked · " + alerts[0] if alerts else "File checks passed"

    def start_import(self, kind, data, temp=None):
        with self.lock:
            if (
                self.job.get("running")
                or self.browser
                or self.uninstall_mode
                or self.active
                or (
                    self.updates.asset
                    and self.updates.info["phase"] in ("working", "restart")
                )
            ):
                raise ValueError(
                    "Close the game and let the current task finish first."
                )
            store = self.lib.game(data["id"]) if kind in ("store", "recheck") else None
            if kind in ("store", "recheck") and not store:
                raise ValueError("Game not found.")
            self.job = dict(
                id=uuid.uuid4().hex,
                kind=kind,
                ask_original=kind == "import" and data.get("ask_original") is True,
                running=True,
                message="Checking files…",
                copying=store["id"] if store else None,
            )
            job = self.job

        def run():
            try:
                system = data.get("system", "auto")
                if kind == "system-file":
                    import_system(self.lib.path, system, data["slot"], data["path"], job, verified_copy)
                    job["imported"] = True
                    message = "Console file saved"
                elif kind == "recheck":
                    message = self.recheck(store)
                    if self.lib.game(store["id"]):
                        job["game"] = store["id"]
                elif kind in ("scan", "inbox", "startup"):
                    result = self.lib.scan(
                        data["path"] if kind == "scan" else self.inbox,
                        system,
                        self.ingest,
                    )
                    message = f"{result['added']} added · {result['skipped']} skipped"
                    if result["ambiguous"]:
                        message += " · Check the review queue"
                    if result["truncated"]:
                        message += " · Stopped at 10,000 files"
                    if result["reason"]:
                        message += " · " + result["reason"]
                else:
                    if kind in ("brave", "download"):
                        with temp or tempfile.TemporaryDirectory(
                            dir=self.lib.path, prefix=".transfer-"
                        ) as work:
                            folder = Path(work)
                            if kind == "brave":
                                path = self.browser_file(folder)
                            else:
                                path = downloads.fetch(
                                    data["url"], folder, data.get("sha", ""), job
                                )
                            game, new = self.ingest(path, system, quarantine=folder)
                    else:
                        if store:
                            path = store["path"]
                            system = store["system"]
                        elif kind == "beacon":
                            path = ROOT / "extras/Beacon.gba"
                        else:
                            path = data["path"]
                        game, new = self.ingest(path, system, store=store)
                    job["game"] = game["id"]
                    message = (
                        "Stored in OMNIS"
                        if game.get("source")
                        else "Linked · keep the original files"
                    )
                    if not new and not store:
                        message = "Already imported · " + message
            except Exception as exc:
                message = str(exc) or "Import failed."
            with self.lock:
                job.update(message=message, running=False, copying=None)

        threading.Thread(target=run, daemon=True).start()
        return {"id": job["id"]}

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
            if game["system"] == "steam":
                break
            cover = Path(game["path"]).with_suffix(ext)
            if (
                cover.is_file()
                and not cover.is_symlink()
                and cover.stat().st_size <= 5 * 1024**2
            ):
                return 200, cover.read_bytes(), mime
        cache = self.lib.path / "covers" / (game["id"] + ".png")
        if cache.is_file():
            return (
                200,
                cache.read_bytes(),
                "image/jpeg" if game["system"] == "steam" else "image/png",
            )
        if game["system"] == "steam":
            image = engines.steam_art(self.steam_root, game["id"][6:])
            if image and image.startswith(b"\xff\xd8"):
                return 200, image, "image/jpeg"
        if game["system"] not in downloads.BOXART_SYSTEMS and game["system"] != "steam":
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
                    if data:
                        with tempfile.TemporaryDirectory(dir=self.lib.path) as work:
                            checked = Path(work) / "checked"
                            downloads.save_cover(checked, data)
                            with self.lock:
                                if not self.uninstall_mode and self.cover_jobs.get(gid) is request:
                                    cache.parent.mkdir(parents=True, exist_ok=True)
                                    checked.replace(cache)
                except (OSError, ValueError):
                    pass
                finally:
                    with self.lock:
                        self.cover_in_flight -= 1
                        if self.cover_jobs.get(gid) is request:
                            self.cover_jobs[gid] = "done"

            threading.Thread(target=fetch, daemon=True).start()
        return 202, b"", "application/octet-stream"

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
                self.progress(g, self.launch_player)["seconds"] += max(
                    0, int(time.time() - self.started)
                )
                self.lib.save()
            self.last_exit = {
                "id": self.active,
                "code": self.proc.returncode,
                "saved": (
                    managed.checkpoint(self.lib.path, g, self.launch_player)
                    > self.before
                    if self.managed and g
                    else None
                ),
            }
            self.proc = None
            self.active = None
            self.launch_player = None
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
            job=dict(self.job),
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
                    {**g, **self.progress(g)},
                    size=self.game_size(g),
                    copyable=can_copy(g["path"]),
                    missing_copy=bool(
                        g.get("source") and not Path(g["path"]).is_file()
                    ),
                    route=route,
                    backup=route == "managed"
                    and (
                        managed.folder(self.lib.path, g, self.player) / "previous.auto"
                    ).is_file(),
                    resume=route == "managed"
                    and bool(managed.checkpoint(self.lib.path, g, self.player)),
                )
            )
        return {
            **self.status(),
            "games": games + list(self.steam_games.values()),
            "players": self.lib.db["players"],
            "player": self.player,
            "steam": self.steam_account,
            "steam_linked": bool(self.lib.db.get("steam")),
            "review": self.lib.db["review"],
            "inbox": str(self.inbox),
            "job": dict(self.job),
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
            "systems": {
                **{k: v[0] for k, v in SYSTEMS.items()},
                **({"steam": "Steam"} if self.steam_games else {}),
            },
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

        def engine_status(key):
            if key == "switch2" and key not in self.lib.db["overrides"]:
                image = switch2_path(self.lib.path)
                return (image, "Installed") if image.is_file() else (None, "Installs on Play")
            return resolve(key, self.lib.db["overrides"], installed, private)

        return [
            {
                "id": k,
                "name": v[0],
                "note": v[5],
                "mode": engine_status(k)[1],
                "ready": bool(engine_status(k)[0]),
                "installable": sys.platform.startswith("linux")
                and k in INSTALLABLE
                and bool(shutil.which("flatpak")),
                "custom": self.lib.db["overrides"].get(k, ""),
            }
            for k, v in ENGINES.items()
            if k not in ("xone", "series", "ps5", "vita")
        ]

    def play(self, gid, cold=False, player=None):
        # Do not hold the UI lock while scanning or downloading missing support.
        with self.lock:
            self.reap()
            if self.active or self.job.get("running") or self.browser or self.uninstall_mode:
                raise ValueError("Finish the current session first.")
            if self.updates.asset and self.updates.info["phase"] in ("working", "restart"):
                raise ValueError("Update in progress.")
            if not player and len(self.lib.db["players"]) == 1:
                player = self.player
            self.validate_player(player)
            if gid in self.steam_games:
                return self.steam_action(gid, "play", player)
            g = self.lib.game(gid)
            if not g:
                raise ValueError("Game not found.")
            if g["system"] in ("xone", "series", "ps5", "vita"):
                raise ValueError("Catalog only. No playback adapter in this version.")
            p = Path(g["path"])
            if not p.is_file():
                raise ValueError("Game missing. Reconnect its storage.")
            files = game_files(p)
            if g.get("scan_blocked") or g.get("scan_warnings"):
                raise ValueError("Playback blocked. Choose Check files in game details.")
            stored = bool(g.get("source"))
            verified = g.get("verified_file" if stored else "linked_files")
            if verified:
                if stored and (verified != list(identity(p)) or len(files) != 1):
                    raise ValueError("Playback blocked. Stored game changed. Choose Check files in game details.")
                if not stored and verified != {str(f): list(identity(f)) for f in files}:
                    raise ValueError("Linked files changed. Choose Check files in game details.")
            ticket = self.job = dict(kind="launch", running=True, message="Starting game…")
        try:
            # Older libraries can lack a recorded import scan. Establish it once.
            if not verified:
                ticket["message"] = "One-time check for an older game…"
                result = self.recheck(g)
                if result != "File checks passed":
                    raise ValueError(result)
            key = SYSTEMS[g["system"]][1]
            switch2_image = None
            if key == "switch2":
                if p.suffix.lower() != ".nup":
                    raise ValueError("Switch 2 playback requires a complete .nup game.")
                play_settings.check_nup(p)
                if key not in self.lib.db["overrides"]:
                    switch2_image = ensure_switch2(self.lib.path, self.job)
            available = {g["system"]} if managed.locate(g["system"], self.lib.path) else set()
            if (self.route(g, available) != "managed" and key in INSTALLABLE
                    and key not in self.lib.db["overrides"]
                    and not resolve(key, {}, flatpaks(), self.private_apps())[0]
                    and ROOT == Path.home() / ".local/share/omniplay-app"):
                self.job["message"] = "Preparing " + ENGINES[key][0]
                self.provision.start(key)
                while self.provision.busy():
                    time.sleep(.2)
                if self.provision.info["failed"]:
                    raise ValueError("Could not install " + ENGINES[key][0] + ". Check your connection and press Play to retry.")
            if key in ("duckstation", "pcsx2", "rpcs3", "xbox", "switch") and self.route(g, available) == "standalone":
                _, mode = resolve(key, self.lib.db["overrides"], flatpaks(), self.private_apps())
                isolated = player != "owner" or not g.get("legacy")
                if mode in ("native", "private") or (isolated and mode == "flatpak"):
                    base = managed.folder(self.lib.path, g, player) / "standalone" if isolated else self.lib.path
                    def configure(source, args):
                        cmd, actual = launch_command(key, str(source or p), {}, flatpaks(), base,
                                                     self.private_apps(), isolated=isolated)
                        if mode != actual:
                            raise ValueError("Emulator changed during setup.")
                        cmd = cmd[:-len(ENGINES[key][3])] + args
                        env = None
                        if mode == "native":
                            scope = confined_player(cmd, None, {}, base, [source] if source else [], None, key)
                        else:
                            scope = contextlib.nullcontext((cmd, {}))
                            env = flatpak_environment(self.lib.path if mode == "private" else None)
                        with scope as (command, params):
                            result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                    timeout=600, **params)
                            if result.returncode:
                                raise ValueError(ENGINES[key][0] + " could not finish console setup.")
                    if key in ("duckstation", "pcsx2"):
                        prepare_bios(key, mode, base, self.lib.path, self.job)
                    if key != "duckstation":
                        setup_console(g["system"], mode, base, self.lib.path, self.job, configure)
            with self.lock:
                self.job["running"] = False
                return self._launch(gid, cold, player, switch2_image=switch2_image)
        finally:
            with self.lock:
                if self.job is ticket:
                    self.job = {}

    def _launch(self, gid, cold=False, player=None, *, switch2_image=None):
        self.reap()
        if self.job.get("running") or self.browser:
            raise ValueError("Wait for the import to finish.")
        if self.active:
            raise ValueError(
                "A game is already running. Save and exit it before launching another."
            )
        if not player and len(self.lib.db["players"]) == 1:
            player = self.player
        self.validate_player(player)
        if gid in self.steam_games:
            return self.steam_action(gid, "play", player)
        g = self.lib.game(gid)
        if not g:
            raise ValueError("Game not found.")
        key = SYSTEMS[g["system"]][1]
        isolated = player != "owner" or not g.get("legacy")
        profile_root = (
            managed.folder(self.lib.path, g, player) / "standalone"
            if isolated
            else self.lib.path
        )
        p = Path(g["path"])
        if not p.is_file():
            raise ValueError("Game missing. Reconnect its storage.")
        files = game_files(p)
        if g.get("scan_blocked") or (
            g.get("verified_file") and (g["verified_file"] != list(identity(p)) or len(files) != 1)
        ):
            raise ValueError("Playback blocked. Choose Check files in game details.")
        if (
            g.get("linked_files")
            and not g.get("source")
            and g["linked_files"] != {str(f): list(identity(f)) for f in files}
        ):
            raise ValueError(
                "Linked files changed. Choose Check files in game details."
            )
        if g["system"] in ("xone", "series", "ps5", "vita"):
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
            self.before = managed.checkpoint(self.lib.path, g, player)
            cmd = managed.plan(
                self.lib.path,
                g,
                self.lib.db.get("profile", "sharp"),
                cold,
                fullscreen=not (embed or host) and self.window_mode == "console",
                prefs=prefs,
                embedded=embed,
                player=player,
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
                profile_root,
                self.private_apps(),
                isolated=isolated, switch2_image=switch2_image,
            )
        if self.window_mode == "desktop" or host:
            game_args = ENGINES[key][3] if not self.managed else []
            if game_args and "-f" in game_args:
                cmd.remove("-f")
            if "Dolphin.Display.Fullscreen=True" in cmd:
                cmd[cmd.index("Dolphin.Display.Fullscreen=True")] = (
                    "Dolphin.Display.Fullscreen=False"
                )
        if mode in ("private", "flatpak"):
            env = {
                k: v
                for k, v in flatpak_environment(
                    self.lib.path if mode == "private" else None
                ).items()
                if k
                in {
                    "HOME",
                    "USER",
                    "PATH",
                    "LANG",
                    "DISPLAY",
                    "WAYLAND_DISPLAY",
                    "XAUTHORITY",
                    "XDG_RUNTIME_DIR",
                    "XDG_DATA_HOME",
                    "XDG_DATA_DIRS",
                    "XDG_CONFIG_HOME",
                    "XDG_SESSION_TYPE",
                    "DBUS_SESSION_BUS_ADDRESS",
                    "FLATPAK_USER_DIR",
                    "XDG_CURRENT_DESKTOP",
                }
            }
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
                "private" if mode == "flatpak" and isolated else mode,
                options,
                self.displays,
                profile_root,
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
                scope = contextlib.nullcontext((cmd, extra))
                if mode not in ("private", "flatpak"):
                    session = (
                        managed.folder(self.lib.path, g, player)
                        if self.managed
                        else None
                    )
                    scope = confined_player(
                        cmd,
                        env,
                        extra,
                        self.lib.path if session else profile_root,
                        files,
                        session,
                        "retroarch" if session else key,
                    )
                    env = None
                with scope as (launch, params):
                    spawn = (
                        spawn_session
                        if launch[0] == "/usr/bin/bwrap"
                        else subprocess.Popen
                    )
                    self.proc = spawn(
                        launch,
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                        env=env,
                        **params,
                    )
        except (OSError, ValueError, subprocess.SubprocessError):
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
        self.lib.db["player"] = self.launch_player = player
        self.progress(g, player)["last_played"] = self.started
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
            or self.browser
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
                    elif path == "/api/system-files":
                        data = checklist(console.lib.path)
                    elif path == "/api/status":
                        data = console.status()
                    elif path == "/api/storage":
                        data = console.storage()
                    elif path.startswith("/api/avatar/"):
                        entry = console.validate_player(path.split("/")[-1])
                        image = console.lib.path / "avatars" / entry["id"]
                        if (
                            entry["avatar"] != "photo"
                            or image.is_symlink()
                            or not image.is_file()
                        ):
                            return self.reply(404, {})
                        raw = image.read_bytes()
                        return self.reply(
                            200,
                            raw,
                            (
                                "image/png"
                                if raw.startswith(b"\x89PNG")
                                else (
                                    "image/jpeg"
                                    if raw.startswith(b"\xff")
                                    else "image/webp"
                                )
                            ),
                        )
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
                        gid = path.split("/")[-1]
                        g = console.lib.game(gid) or console.steam_games.get(gid)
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
                if path == "/api/decision":
                    console.decide(d)
                    return self.reply(200, {})
                if path == "/api/steam-connect":
                    return self.reply(200, console.steam_connect(d))
                if path == "/api/play":
                    return self.reply(200, console.play(d["id"], bool(d.get("cold")), d.get("player")))
                if path == "/api/brave":
                    console.open_browser(d.get("url"))
                    return self.reply(200, {})
                if path in (
                    "/api/system-file",
                    "/api/store",
                    "/api/recheck",
                    "/api/import",
                    "/api/scan",
                    "/api/inbox",
                    "/api/beacon",
                    "/api/download",
                ):
                    return self.reply(200, console.start_import(path[5:], d))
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
                    if path == "/api/forget-saves":
                        console.forget_saves(d["token"])
                    elif path == "/api/steam-disconnect":
                        for k in ("steam", "steam_owned", "steam_favorites"):
                            lib.db.pop(k, None)
                        console.steam_account = None
                        console.steam_games = {}
                        lib.save()
                    elif path == "/api/steam-uninstall":
                        result = console.steam_action(d["id"], "uninstall")
                    elif path == "/api/favorite" and d.get("id") in console.steam_games:
                        fav = lib.db.setdefault("steam_favorites", [])
                        aid = d["id"][6:]
                        if aid in fav:
                            fav.remove(aid)
                        else:
                            fav.append(aid)
                        console.steam_games[d["id"]]["favorite"] = aid in fav
                        lib.save()
                    elif path == "/api/player":
                        result = console.edit_player(d)
                    elif path == "/api/retry-cover":
                        game = lib.game(d["id"])
                        if not game:
                            raise ValueError("Game not found.")
                        if game["system"] not in downloads.BOXART_SYSTEMS:
                            raise ValueError(
                                "No online cover source for this console. Use Choose cover."
                            )
                        console.cover_jobs.pop(game["id"], None)
                    elif path == "/api/set-cover":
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
                        base = managed.folder(lib.path, g, console.player)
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
                            if g.get("source") and "mode" not in d:
                                # Older clients only requested removal of the listing.
                                lib.db["games"].remove(g)
                                lib.index = {
                                    k: v for k, v in lib.index.items() if v is not g
                                }
                                lib.db["ignored"].extend([g["path"], g["source"]])
                                lib.save()
                            else:
                                console.remove_game(g, d.get("mode", "unlink"))
                            return self.reply(200, {})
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
        c.start_import("startup", {})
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
