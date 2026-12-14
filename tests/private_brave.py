"""Use the real Linux sandbox and a generated offline page. No browser egress."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import devices
import downloads


def smoke(root):
    print(
        "Testing private display and input. System Brave:",
        Path("/opt/brave.com/brave/brave").is_file(),
        flush=True,
    )
    browser = Path("/opt/brave.com/brave/brave")
    if not browser.exists():
        devices.fetch_browser(root)
        subprocess.run(
            ["dpkg-deb", "-x", str(root / "brave.deb"), str(root / "browser")],
            check=True,
        )
        browser = root / "browser/opt/brave.com/brave/brave"
    print(
        "Testing",
        subprocess.check_output([browser, "--version"], text=True).strip(),
        flush=True,
    )
    sample = """<!doctype html><body style="background:#174d9b"><a id="link" download="Sample.gba" href="data:application/octet-stream;base64,T01OSVM=">Test</a>
    <script>document.addEventListener('click',e=>{if(e.target.id!='link')document.querySelector('#link').click()})</script></body>"""
    page = "data:text/html," + quote(sample, safe="")
    original = Path(devices.__file__).read_text()
    assert original.count("https://search.brave.com/") == 1
    script = root / "fixture.py"
    script.write_text(
        original.replace("https://search.brave.com/", page).replace('"/opt/brave.com/brave/brave",',
            '"/usr/bin/strace", "-f", "-e", "trace=%process,unshare,prctl,chroot,capset,setns,openat,write", "-e", "status=failed", "/opt/brave.com/brave/brave",').replace(
            '"--no-first-run",', '"--no-first-run", "--enable-logging=stderr", "--v=1",'
        )
    )
    incoming = root / "empty"
    incoming.mkdir()
    fd = os.memfd_create("OMNIS test", os.MFD_CLOEXEC)
    os.ftruncate(fd, devices.WEB_BYTES)
    parent, channel = socket.socketpair()
    with parent, channel, patch.object(devices, "__file__", str(script)):
        command = devices.web_command(browser, incoming, fd, channel.fileno(), root)
        with subprocess.Popen(
            command,
            pass_fds=(fd, channel.fileno()),
            stdin=subprocess.PIPE,
            env=devices.web_env(),
            start_new_session=True,
        ) as proc:
            try:
                for i in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("Browser stopped unexpectedly")
                    frame = os.pread(fd, devices.WEB_BYTES, 0)
                    if frame.count(bytes.fromhex("9b4d17")) > 50000:
                        print("Verified private browser pixels", flush=True)
                        break
                    time.sleep(0.25)
                else:
                    raise RuntimeError("No offline page on private display")
                for event in [(0, 420, 360, 0), (1, 1, 1, 0), (1, 1, 0, 0)]:
                    proc.stdin.write(devices.WEB_EVENT.pack(*event))
                proc.stdin.flush()
                for _ in range(80):
                    output = incoming / "Sample.gba"
                    if output.is_file() and output.read_bytes() == b"OMNIS":
                        break
                    time.sleep(0.25)
                else:
                    raise RuntimeError("No completed browser download")
            finally:
                proc.stdin.close()
                proc.wait(timeout=10)
                os.close(fd)
    print("PASS isolated Brave, input and download")
    with tempfile.TemporaryFile() as out:
        code, error = downloads.worker(Path("/usr/bin/true"), "yara", out, 1 << 20)
        out.seek(0)
        assert code == 0 and b"Host_application" in out.read(), error
    print("PASS sandboxed YARA")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        smoke(Path(work))
