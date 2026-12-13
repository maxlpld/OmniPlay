"""Explicit, single-file HTTPS downloads to a private inbox. Never execute imports."""

import hashlib, http.client, ipaddress, socket, ssl, tempfile, os, shutil, re
from pathlib import Path
from urllib.parse import urlsplit, unquote, urljoin
from engines import candidates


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
        not candidates(name)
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
            limit = min(128 * 1024**3, shutil.disk_usage(root).free - 512 * 1024**2)
            if (total or 0) > limit:
                raise ValueError("Insufficient space or file exceeds 128 GiB.")
            digest = hashlib.sha256()
            size = 0
            with tempfile.NamedTemporaryFile(dir=root, prefix=".partial-") as tmp:
                while data := response.read(1024**2):
                    size += len(data)
                    if size > limit:
                        raise ValueError("Download too large.")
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
}


def cover_names(game):
    from pathlib import Path
    import unicodedata, re

    title = unicodedata.normalize("NFKD", Path(game["path"]).stem)
    title = "".join(c for c in title if not unicodedata.combining(c))
    title = re.sub(r"[&*/:`<>?\\|]", "_", title).strip()
    simplified = re.sub(r"\s*\((?:Rev [^)]+|v\d[^)]*)\)$", "", title, flags=re.I)
    names = [title, simplified]
    if "(" not in simplified:
        names.extend(
            f"{simplified} ({region})" for region in ("USA", "Europe", "Japan")
        )
    return list(dict.fromkeys(names))


def fetch_cover(game):
    from urllib.parse import quote
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError

    system = BOXART_SYSTEMS.get(game["system"])
    if not system:
        return None
    for name in cover_names(game):
        filename = quote(name + ".png", safe="")
        url = f"https://raw.githubusercontent.com/libretro-thumbnails/{system}/master/Named_Boxarts/{filename}"
        try:
            with urlopen(
                Request(url, headers={"User-Agent": "OmniPlay"}), timeout=5
            ) as response:
                data = response.read(5 * 1024**2 + 1)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        if len(data) > 5 * 1024**2 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            continue
        return data
    return None


def save_cover(destination, data):
    from tempfile import NamedTemporaryFile

    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as file:
        file.write(data)
    Path(file.name).replace(destination)
