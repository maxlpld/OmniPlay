"""Small bounded probes. Never infer a platform from an ISO suffix alone."""

import re
from pathlib import Path


def extend(systems, engines):
    for key, label, ext, other in [
        ("sms", "Master System", "sms", ""),
        ("gg", "Game Gear", "gg", ""),
        ("pce", "PC Engine", "pce", ""),
        ("lynx", "Atari Lynx", "lnx", ""),
        ("a2600", "Atari 2600", "a26", "bin"),
        ("saturn", "Sega Saturn", "", "cue chd iso"),
        ("segacd", "Sega CD", "", "cue chd iso"),
        ("xbox", "Xbox", "xbe", "iso"),
        ("x360", "Xbox 360", "xex", "iso"),
        ("vita", "PS Vita", "vpk", ""),
        ("xone", "Xbox One", "", "xvc iso"),
        ("series", "Xbox Series X|S", "", "xvc iso"),
        ("ps5", "PlayStation 5", "", "pkg bin"),
        ("switch2", "Nintendo Switch 2", "", "xci nsp"),
    ]:
        systems[key] = (
            label,
            key,
            ["." + x for x in ext.split()],
            ["." + x for x in other.split()],
        )
        note = "Custom launcher · check title compatibility"
        if key in ["xone", "series", "ps5", "switch2", "vita"]:
            note = "Catalog only · no built-in playback"
        engines[key] = (label, [], None, ["{rom}"], [], note)
    systems["ps4"][3].append(".pkg")
    systems["ps3"][3].append(".pkg")
    systems["genesis"][2].remove(".md")
    systems["genesis"][3].append(".md")
    for ext in (".xci", ".nsp"):
        systems["switch"][2].remove(ext)
        systems["switch"][3].append(ext)
    engines["dolphin"][1].remove("dolphin")  # KDE file manager
    engines["dolphin"][3].insert(0, "-f")
    engines["cemu"][3].insert(0, "-f")
    engines["xbox"][1].append("xemu")
    engines["xbox"][3][:] = ["-full-screen", "-dvd_path", "{rom}"]


def probe(p, choices, systems):
    if not choices:
        return
    ext = p.suffix.lower()
    if len(choices) == 1 and ext != ".md":
        return choices[0]
    if p.is_file():
        with p.open("rb") as f:
            h = f.read(512)
            if "wii" in choices and h[24:28] == bytes.fromhex("5d1c9ea3"):
                return "wii"
            if "gc" in choices and h[28:32] == bytes.fromhex("c2339f3d"):
                return "gc"
            if "genesis" in choices and h[256:260] == b"SEGA":
                return "genesis"
            if ext == ".pkg":
                if h[:4] == b"\x7fCNT":
                    return "ps4"
            if ext == ".iso":
                f.seek(32768)
                block = f.read(128 * 1024)
                if b"PSP_GAME" in block:
                    return "psp"
                if b"SEGA SEGASATURN" in h:
                    return "saturn"
                if b"SEGADISCSYSTEM" in h:
                    return "segacd"
                if b"MICROSOFT*XBOX*MEDIA" in block:
                    if b"default.xbe" in block.lower():
                        return "xbox"
                    if b"default.xex" in block.lower():
                        return "x360"
                if b"PLAYSTATION" in block:
                    f.seek(0)
                    boot = f.read(2**20).upper()
                    if b"BOOT2" in boot or b"CDROM0:" in boot:
                        return "ps2"
                    if b"CDROM:" in boot:
                        return "ps1"
    if p.name.lower() == "eboot.bin":
        if (
            p.parent.name.upper() == "USRDIR"
            and p.parent.parent.name.upper() == "PS3_GAME"
        ):
            return "ps3"
        if (p.parent / "sce_sys" / "param.sfo").is_file():
            return "ps4"
    aliases = {
        "psx": "ps1",
        "gamecube": "gc",
        "xbox360": "x360",
        "megadrive": "genesis",
    }
    for folder in list(p.parents)[:3]:
        tag = re.sub("[^a-z0-9]", "", folder.name.lower())
        for k in choices:
            if aliases.get(tag, tag) in (
                k,
                re.sub("[^a-z0-9]", "", systems[k][0].lower()),
            ):
                return k


def companions(file):
    if file.suffix.lower() not in (".cue", ".m3u", ".gdi"):
        return []
    with file.open("rb") as f:
        lines = f.read(131072).decode("utf-8-sig", "replace").splitlines()
    out = []
    for line in lines:
        if file.suffix.lower() == ".m3u":
            name = line.strip()
            if not name or name.startswith("#"):
                continue
        else:
            m = re.match(
                r'\s*(?:FILE|\d+\s+\d+\s+\d+\s+\d+)\s+(?:"([^"]+)"|(\S+))', line, re.I
            )
            if not m:
                continue
            name = m[1] or m[2]
        out.append(file.parent / name.replace("\\", "/"))
    return out
