"""Explicit, single-file HTTPS downloads to a private inbox. Never execute imports."""

import hashlib, http.client, ipaddress, socket, ssl, tempfile, os, shutil, re
from pathlib import Path
from urllib.parse import urlsplit, unquote, urljoin
import json, stat, subprocess, sys

if __name__ != "__main__":
    from engines import candidates
    from devices import sandbox


def archive(path):
    return Path(path).suffix.lower() in (
        ".zip",
        ".7z",
        ".rar",
        ".tar",
        ".tgz",
        ".txz",
    ) or str(path).lower().endswith((".tar.gz", ".tar.xz", ".tar.bz2"))


def _unpack(index):
    """Runs only in the worker. Never use an archive member name as an output path."""
    import ctypes as c

    lib = c.CDLL("libarchive.so.13")
    ptr, integer, size, string = c.c_void_p, c.c_int, c.c_longlong, c.c_char_p

    def api(name, result=integer, *args):
        fn = getattr(lib, "archive_" + name)
        fn.restype = result
        fn.argtypes = args or [ptr]
        return fn

    new = lib.archive_read_new
    new.restype = ptr
    handle = new()

    def check(code):
        if code != 0:
            raise ValueError("Unreadable, damaged or encrypted archive.")

    for fmt in ("zip", "7zip", "rar", "rar5", "tar"):
        api("read_support_format_" + fmt)(handle)
    for filt in ("gzip", "bzip2", "xz"):
        check(api("read_support_filter_" + filt)(handle))
    check(
        api("read_open_filename", integer, ptr, string, c.c_size_t)(
            handle, b"/input", 65536
        )
    )
    entry = ptr()
    entries = []
    seen = set()
    total = 0
    ceiling = min(128 << 30, max(64 << 20, os.stat("/input").st_size * 250))
    while True:
        status = api("read_next_header", integer, ptr, ptr)(handle, c.byref(entry))
        if status == 1:
            break
        check(status)
        raw = api("entry_pathname", string)(entry)
        if not raw or len(raw) > 1024:
            raise ValueError("Invalid archive filename.")
        name = raw.decode("utf8").rstrip("/")
        kind = api("entry_filetype")(entry)
        length = api("entry_size", size)(entry)
        if (
            len(seen) >= 256
            or name.casefold() in seen
            or kind not in (stat.S_IFDIR, stat.S_IFREG)
            or api("entry_hardlink", string)(entry)
            or api("entry_symlink", string)(entry)
            or api("entry_is_encrypted")(entry)
            or not valid_name(name)
        ):
            raise ValueError(
                "Unsafe path, link, encryption, duplicate or too many entries."
            )
        seen.add(name.casefold())
        total += length
        if length < 0 or total > ceiling:
            raise ValueError("Archive expansion limit exceeded.")
        if kind == stat.S_IFREG:
            if len(entries) == index:
                buf = c.create_string_buffer(1024**2)
                read = api("read_data", size, ptr, ptr, c.c_size_t)
                written = 0
                while True:
                    count = read(handle, buf, len(buf))
                    if not count:
                        break
                    if count < 0 or written + count > length:
                        raise ValueError("Archive integrity check failed.")
                    sys.stdout.buffer.write(buf.raw[:count])
                    written += count
                if written != length:
                    raise ValueError("Incomplete archive entry.")
                return
            entries.append([name, length])
        check(api("read_data_skip")(handle))
    if index != -1:
        raise ValueError("Entry missing.")
    print(json.dumps(entries))


def valid_name(name):
    return not re.search(r"[\\:\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", name) and all(
        part not in ("", ".", "..") and len(part.encode()) <= 255
        for part in name.split("/")
    )


# Small, auditable local rules. YARA complements the distribution's AV database.
RULES = r"""
rule Host_application {
    condition:
        uint32(0) == 0x464c457f or
        (uint16(0) == 0x5a4d and uint32(uint32(0x3c)) == 0x4550) or
        uint32(0) == 0xfeedfacf or uint32(0) == 0xfeedface or
        (uint32(0) == 76 and uint32(4) == 0x00021401)
}
rule Desktop_launcher_or_script {
    strings:
        $desktop = "[Desktop Entry]" ascii
        $exec = "Exec=" ascii
        $interpreter = "#!" ascii
        $powershell = "powershell" ascii wide nocase
        $encoded = "-encodedcommand" ascii wide nocase
        $batch = "@echo off" nocase
    condition:
        ($desktop in (0..4096) and $exec in (0..16384)) or
        $interpreter at 0 or $batch in (0..3) or
        ($powershell in (0..16384) and $encoded in (0..16384))
}
rule Antivirus_test_marker {
    strings:
        $test = "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!"
    condition:
        $test
}
"""

def firmware_stream(source, out):
    import zipfile
    with zipfile.ZipFile(source) as archive:
        seen = set()
        total = 0
        for item in archive.infolist():
            if item.is_dir():
                continue
            name = Path(item.filename).name.lower()
            total += item.file_size
            if (not valid_name(item.filename) or not re.fullmatch(r"[a-f0-9]{32}\.nca", name)
                    or name in seen or len(seen) >= 1024 or not item.file_size
                    or total > 1 << 30 or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError("Invalid firmware.")
            seen.add(name)
            out.write(f"{name} {item.file_size}\n".encode())
            with archive.open(item) as part:
                shutil.copyfileobj(part, out, 1 << 20)
        if not seen:
            raise ValueError("Empty firmware.")


if __name__ == "__main__":
    import resource

    def limit(key, amount):
        resource.setrlimit(key, (amount, amount))

    limit(resource.RLIMIT_FSIZE, int(sys.argv[1]))
    limit(resource.RLIMIT_AS, 4 << 30)
    limit(resource.RLIMIT_CPU, 600)
    limit(resource.RLIMIT_CORE, 0)
    if sys.argv[2] == "firmware":
        firmware_stream("/input", sys.stdout.buffer)
        sys.exit(0)
    if sys.argv[2] == "yara":
        Path("/tmp/check.yar").write_text(RULES)
        os.execv("/yara", ["/yara", "--timeout=480", "/tmp/check.yar", "/input"])
    if sys.argv[2] == "mime":
        os.execv("/usr/bin/file", ["file", "-b", "--mime-type", "--", "/input"])
    if sys.argv[2] == "scan":
        os.execv(
            "/scanner",
            [
                "/scanner",
                "--database=/db",
                "--tempdir=/tmp",
                "--no-summary",
                "--fail-if-cvd-older-than=7",
                "--alert-encrypted=yes",
                "--alert-exceeds-max=yes",
                "--max-filesize=1900M",
                "--max-scansize=3800M",
                "--max-scantime=0",
                "/input",
            ],
        )
    try:
        _unpack(int(sys.argv[2]))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
    sys.exit(0)


SCANNER = Path("/usr/bin/clamscan")
YARA = Path("/usr/bin/yara")
DATABASE = Path("/var/lib/clamav")
# Per-worker budget, independent of title size. Adjacent reads overlap.
SCAN_BLOCK = 1024 << 20
OVERLAP = 1 << 20


def worker(path, action, out, limit):
    with sandbox() as (args, fd), tempfile.TemporaryFile() as errors:
        args += [
            "--ro-bind",
            str(path),
            "/input",
            "--ro-bind",
            str(Path(__file__).resolve()),
            "/worker.py",
        ]
        if action == "yara":
            args += ["--ro-bind", str(YARA), "/yara"]
        if action == "scan":
            certs = Path("/etc/clamav/certs")
            if certs.is_dir():
                args += ["--ro-bind", str(certs), str(certs)]
            args += [
                "--ro-bind",
                str(SCANNER),
                "/scanner",
                "--ro-bind",
                str(DATABASE),
                "/db",
            ]
        result = subprocess.run(
            args
            + [
                "--",
                "/usr/bin/python3",
                "-I",
                "-S",
                "/worker.py",
                str(limit),
                str(action),
            ],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=errors,
            pass_fds=(fd,),
            timeout=900,
            start_new_session=True,
            env={"PATH": "/usr/bin:/bin"},
        )
        errors.seek(0)
        return result.returncode, errors.read(512).decode("utf8", "replace").strip()


def inspect_archive(path):
    with tempfile.TemporaryFile() as out:
        code, error = worker(path, -1, out, 2 << 20)
        if code:
            raise ValueError(error or "Archive inspection failed.")
        out.seek(0)
        entries = json.load(out)
    if not isinstance(entries, list) or len(entries) > 256:
        raise ValueError("Invalid archive index.")
    games = []
    for i, (name, length) in enumerate(entries):
        if not valid_name(name) or not 0 <= length <= 128 << 30:
            raise ValueError("Invalid archive index.")
        if candidates(name) and not (
            Path(name).suffix.lower() == ".md" and len(entries) > 1
        ):
            games.append((i, Path(name).name, length))
    if (
        len(games) != 1
        or not games[0][2]
        or any(re.search(r"\.wbf\d+$", name, re.I) for name, _ in entries)
    ):
        raise ValueError("Choose an archive containing one complete game.")
    return games[0], len(entries)


def extract(path, entry, folder):
    index, name, length = entry
    if length > shutil.disk_usage(folder).free - (128 << 20):
        raise ValueError("Insufficient space to extract the game.")
    target = folder / name
    with target.open("xb") as out:
        code, error = worker(path, index, out, length)
        if code or out.tell() != length or os.fstat(out.fileno()).st_size != length:
            raise ValueError(error or "Incomplete extraction.")
        os.fsync(out.fileno())
    return target


class Detection(str):
    """A positive AV signature, distinct from limits and operational errors."""


def _scan(path):
    with tempfile.TemporaryFile() as out:
        code, error = worker(path, "scan", out, 4 << 30)
        out.seek(0)
        output = out.read(4096).decode("utf8", "replace").strip()
    if code == 0 and output == "/input: OK" and not error:
        return ""
    if code == 1 and "FOUND" in output:
        name = output.removeprefix("/input: ")
        message = "ClamAV flagged " + name[:180]
        if (not output.startswith("/input: ") or not name.endswith(" FOUND")
                or name.startswith(("Heuristics.", "Encrypted.")) or error):
            return message
        return Detection(message)
    return (
        "Incomplete ClamAV scan. "
        + (error or output or "Check signature updates.")[:240]
    )


def _clam(path, job, progress=""):
    """Return a warning on any detection, missing coverage or scanner failure."""
    job["message"] = progress + " · ClamAV" if progress else "Checking with ClamAV…"
    if not SCANNER.is_file() or not DATABASE.is_dir():
        return "ClamAV or its signatures are missing. Run the latest OMNIS installer."
    try:
        length = path.stat().st_size
        if not length:
            return "Empty file."
        return _scan(path)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return "Scan incomplete. " + str(exc)


def scan(path, job):
    """Run content checks over every byte. File type is a whole-file property."""
    try:
        before = path.stat()
        if before.st_size <= SCAN_BLOCK:
            return _checks(path, job)
        with tempfile.TemporaryDirectory(prefix="omnis-scan-") as work, path.open("rb") as src:
            part = Path(work) / "segment"
            if shutil.disk_usage(work).free < SCAN_BLOCK + OVERLAP + (32 << 20):
                return "Not enough temporary space for scanning. Free 1.1 GiB and retry."
            total = before.st_size
            for offset in range(0, total, SCAN_BLOCK):
                start, end = max(0, offset - OVERLAP), min(offset + SCAN_BLOCK, total)
                label = f"Scanning game · {100 * offset // total}%"
                job["message"] = label
                src.seek(start)
                with part.open("wb") as out:
                    while src.tell() < end:
                        data = src.read(min(4 << 20, end - src.tell()))
                        if not data:
                            return "File shortened during scanning."
                        out.write(data)
                warning = _checks(part, job, segment=True, progress=label)
                if warning:
                    return warning
            result = _checks(path, job, mime_only=True)
            after = path.stat()
            if (not os.path.samestat(before, after) or before.st_size != after.st_size
                    or before.st_ctime_ns != after.st_ctime_ns):
                return "File changed during scanning."
            return result
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return "Scan incomplete. " + str(exc)


def _checks(path, job, *, segment=False, mime_only=False, progress=""):
    warnings = [] if mime_only else [_clam(path, job, progress)]
    for action, label in (("yara", "YARA"), ("mime", "File type")):
        if (segment and action == "mime") or (mime_only and action == "yara"):
            continue
        job["message"] = (progress or "Checking") + " · " + label
        try:
            with tempfile.TemporaryFile() as output:
                status, error = worker(path, action, output, 1 << 20)
                output.seek(0)
                value = output.read(1024).decode("utf8", "replace").strip()
            if status or error:
                warnings.append(
                    label + " check incomplete. Check the OMNIS installation."
                )
            elif action == "yara" and value:
                warnings.append(
                    "YARA flagged "
                    + ", ".join(
                        line.split()[0] for line in value.splitlines() if line.strip()
                    )
                )
            elif action == "mime":
                if "/" not in value or value.startswith("ERROR"):
                    warnings.append("File type check incomplete.")
                elif value in {
                    "application/x-dosexec",
                    "application/x-executable",
                    "application/x-sharedlib",
                    "application/x-pie-executable",
                    "application/x-ms-shortcut",
                    "application/x-msdownload",
                    "application/vnd.microsoft.portable-executable",
                    "application/x-mach-binary",
                    "application/x-shellscript",
                    "application/javascript",
                    "text/html",
                    "text/javascript",
                    "application/pdf",
                    "application/x-desktop",
                    "application/x-msi",
                    "application/x-bat",
                    "image/svg+xml",
                } or value.startswith("text/x-"):
                    warnings.append("Unexpected content · " + value)
                elif (
                    not archive(path)
                    and path.suffix.lower() != ".vpk"
                    and value
                    in {
                        "application/zip",
                        "application/x-rar",
                        "application/vnd.rar",
                        "application/x-7z-compressed",
                        "application/gzip",
                        "application/x-xz",
                    }
                ):
                    warnings.append("Archive disguised as a game.")
        except (OSError, ValueError, subprocess.SubprocessError):
            warnings.append(label + " check incomplete.")
    report = " ".join(x for x in warnings if x)
    return Detection(report) if warnings and isinstance(warnings[0], Detection) else report


class PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        for family, kind, proto, _, addr in socket.getaddrinfo(
            self.host, 443, type=socket.SOCK_STREAM
        ):
            ip = ipaddress.ip_address(addr[0])
            if not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None):
                continue
            with socket.socket(family, kind, proto) as sock:
                sock.settimeout(30)
                try:
                    sock.connect(addr)
                except OSError:
                    continue
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
        raise ValueError("A public HTTPS server is required.")


def fetch(url, root, expected, status):
    if expected and not re.fullmatch("[a-fA-F0-9]{64}", expected):
        raise ValueError("Invalid SHA-256.")
    name = Path(unquote(urlsplit(url).path)).name
    if (
        not (candidates(name) or archive(name))
        or name.startswith(".")
        or any(ord(c) < 32 for c in name)
        or Path(name).suffix.lower() in (".cue", ".m3u", ".gdi", ".md")
    ):
        raise ValueError(
            "Use a direct link ending in a supported single game file extension."
        )
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = root / name
    if target.exists():
        raise ValueError("Already downloaded. Scan your inbox.")
    for _ in range(5):
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username != None
            or u.port not in (443, None)
        ):
            raise ValueError("Use an HTTPS link on port 443.")
        conn = PublicHTTPS(u.hostname, context=ssl.create_default_context())
        try:
            conn.request(
                "GET",
                u.path + ("?" + u.query if u.query else ""),
                headers={"User-Agent": "OmniPlay/0.2"},
            )
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location") or "")
                continue
            if response.status != 200 or response.getheader(
                "Content-Type", ""
            ).lower().startswith("text/"):
                raise ValueError("Expected a game file. HTTP " + str(response.status))
            total = response.length
            limit = shutil.disk_usage(root).free - (512 << 20)
            if (total or 0) > limit:
                raise ValueError("Insufficient space for this download.")
            digest = hashlib.sha256()
            size = 0
            with tempfile.NamedTemporaryFile(dir=root, prefix=".partial-") as tmp:
                while data := response.read(1024**2):
                    size += len(data)
                    if size > limit:
                        raise ValueError("Insufficient space for this download.")
                    tmp.write(data)
                    digest.update(data)
                    status["message"] = f"{size/1048576:.1f} MiB received" + (
                        f" of {total/1048576:.1f}" if total else ""
                    )
                if not size or (total != None and size != total):
                    raise ValueError("Incomplete download.")
                if expected and digest.hexdigest() != expected.lower():
                    raise ValueError("SHA-256 mismatch.")
                tmp.flush()
                os.fsync(tmp.fileno())
                os.link(tmp.name, target)
            return target
        finally:
            conn.close()
    raise ValueError("Too many redirects.")


# No ROM content is sent. Cover lookups use the console and filename stem.
BOXART_SYSTEMS = {
    "nds": "Nintendo_-_Nintendo_DS",
    "gba": "Nintendo_-_Game_Boy_Advance",
    "gb": "Nintendo_-_Game_Boy",
    "gbc": "Nintendo_-_Game_Boy_Color",
    "nes": "Nintendo_-_Nintendo_Entertainment_System",
    "snes": "Nintendo_-_Super_Nintendo_Entertainment_System",
    "n64": "Nintendo_-_Nintendo_64",
    "3ds": "Nintendo_-_Nintendo_3DS",
    "gc": "Nintendo_-_GameCube",
    "wii": "Nintendo_-_Wii",
    "ps1": "Sony_-_PlayStation",
    "psp": "Sony_-_PlayStation_Portable",
    "genesis": "Sega_-_Mega_Drive_-_Genesis",
    "dreamcast": "Sega_-_Dreamcast",
    "wiiu": "Nintendo_-_Wii_U",
    "ps2": "Sony_-_PlayStation_2",
    "ps3": "Sony_-_PlayStation_3",
    "ps4": "Sony_-_PlayStation_4",
    "vita": "Sony_-_PlayStation_Vita",
    "xbox": "Microsoft_-_Xbox",
    "x360": "Microsoft_-_Xbox_360",
    "saturn": "Sega_-_Saturn",
    "segacd": "Sega_-_Mega-CD_-_Sega_CD",
    "gg": "Sega_-_Game_Gear",
    "sms": "Sega_-_Master_System_-_Mark_III",
    "pce": "NEC_-_PC_Engine_-_TurboGrafx_16",
    "lynx": "Atari_-_Lynx",
    "a2600": "Atari_-_2600",
}


def game_title(path):
    return re.sub(r"\.nkit$", "", Path(path).stem, flags=re.I)


def cover_names(game):
    from pathlib import Path
    import unicodedata, re

    title = game_title(game["path"])
    if game.get("name") and game["name"] != title.replace("_", " "):
        title = game["name"]
    title = unicodedata.normalize("NFKD", title)
    title = "".join(c for c in title if not unicodedata.combining(c))
    title = re.sub(r"[&*/:`<>?\\|]", "_", title).strip()
    simplified = re.sub(
        r"(\s*\((?:Rev [^)]+|v\d[^)]*|Disc \d+)\))+$", "", title, flags=re.I
    )
    names = [title, simplified]
    if "(" not in simplified:
        names.extend(
            f"{simplified} ({region})" for region in ("USA", "Europe", "Japan")
        )
    return list(dict.fromkeys(names))


def cover_urls(game):
    from urllib.parse import quote

    if game["system"] == "steam" and re.fullmatch(r"steam-[1-9][0-9]{0,9}", game["id"]):
        yield "https://cdn.cloudflare.steamstatic.com/steam/apps/" + game["id"][
            6:
        ] + "/library_600x900.jpg"
        return
    if game["system"] in ("gc", "wii"):
        try:
            with Path(game["path"]).open("rb") as stream:
                header = stream.read(32)
        except OSError:
            header = b""
        if (
            header[24:28] == bytes.fromhex("5d1c9ea3")
            or header[28:32] == bytes.fromhex("c2339f3d")
        ) and re.fullmatch(b"[A-Z0-9]{6}", header[:6]):
            code = header[:6].decode("ascii")
            region = {
                "E": "US",
                "J": "JA",
                "K": "KO",
                "F": "FR",
                "D": "DE",
                "S": "ES",
                "I": "IT",
            }.get(code[3], "EN")
            yield f"https://art.gametdb.com/wii/cover/{region}/{code}.png"
            if region != "EN":
                yield f"https://art.gametdb.com/wii/cover/EN/{code}.png"
    system = BOXART_SYSTEMS.get(game["system"])
    if system:
        for name in cover_names(game):
            filename = quote(name + ".png", safe="")
            yield f"https://raw.githubusercontent.com/libretro-thumbnails/{system}/master/Named_Boxarts/{filename}"


def fetch_cover(game):
    from urllib.request import Request, urlopen

    for url in cover_urls(game):
        try:
            with urlopen(
                Request(url, headers={"User-Agent": "OmniPlay"}), timeout=5
            ) as response:
                data = response.read(5 * 1024**2 + 1)
        except (OSError, http.client.HTTPException):
            continue
        if len(data) > 5 * 1024**2 or not data.startswith(
            b"\xff\xd8\xff" if game["system"] == "steam" else b"\x89PNG\r\n\x1a\n"
        ):
            continue
        return data
    return None


def save_cover(destination, data):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        image = Path(work) / "artwork"
        image.write_bytes(data)
        if scan(image, {}):
            raise ValueError("Artwork failed protection checks.")
        image.replace(destination)
