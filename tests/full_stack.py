"""Install in an isolated HOME, run real browser and RetroArch via a timed headless wrapper."""

import os, subprocess, tempfile, shutil, shlex
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as work:
    home = Path(work)
    env = {**os.environ, "HOME": work, "XDG_CONFIG_HOME": work}
    subprocess.run(["bash", "install.sh", "--autostart"], cwd=ROOT, env=env, check=True)
    assert (home / ".config/autostart/omniplay.desktop").exists()
    assert (home / ".local/share/omniplay-app/extras/Beacon.gba").is_file()
    desktop = home / ".local/bin/omniplay"
    cfg = home / "null.cfg"
    cfg.write_text(
        'video_driver = "null"\naudio_driver = "null"\ninput_driver = "null"\ninput_joypad_driver = "null"\n'
    )
    emulator = shutil.which("retroarch")
    assert emulator, "Install RetroArch"
    wrapper = home / "retroarch"
    wrapper.write_text(
        "#!/bin/sh\nsleep .5\ncat > /tmp/test.cfg <<'END'\n"
        + cfg.read_text()
        + "END\nexec "
        + shlex.quote(emulator)
        + " -c /tmp/test.cfg"
        + ' --max-frames=120 "$@"\n'
    )
    wrapper.chmod(0o755)
    env["PATH"] = work + ":" + env["PATH"]
    proc = subprocess.Popen(
        [desktop, "--no-browser", "--console"],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        proc.stdout.readline()
        url = proc.stdout.readline().strip().split("Open: ", 1)[1]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=shutil.which("chromium"),
                headless=True,
                args=["--no-sandbox"],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.locator("[data-beacon]").click()
            button = page.locator("[data-decision=override],dialog [data-play]").first
            button.wait_for()
            if button.get_attribute("data-decision") == "override":
                button.click()
            page.locator("dialog [data-play]").click()
            page.locator("#running").wait_for()
            page.locator("#running").wait_for(state="hidden")
            page.get_by_text("Resume", exact=True).wait_for()
            if os.environ.get("PREVIEW"):
                page.wait_for_timeout(5700)
                page.screenshot(path=os.environ["PREVIEW"])
            page.locator(".hero [data-play]").click()
            page.locator("#running").wait_for()
            page.locator("#running").wait_for(state="hidden")
            log = (home / ".local/share/omniplay/game.log").read_text()
            assert "Auto-loading save state" in log, log[-1000:]
            page.locator(".hero [data-game]").click()
            page.locator("[data-restore]").click()
            page.locator("[data-recover]").click()
            page.locator("dialog [data-play]").wait_for()
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    subprocess.run(["bash", "uninstall.sh"], cwd=ROOT, env=env, check=True)
    assert not desktop.exists() and list(
        home.glob(".local/share/omniplay/sessions/*/states/*.auto")
    )
    print(
        "PASS: install → UI → real core → resume → recover → uninstall retaining state"
    )
