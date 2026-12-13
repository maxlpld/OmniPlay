"""Optional UI integration test. Requires Playwright and Chromium; not runtime dependencies."""

import tempfile, subprocess, sys, re, time, shutil, os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    rom = path / "Example Game.gba"
    rom.write_bytes(b"MZplaceholder")
    import zipfile

    second = path / "Second Game.zip"
    with zipfile.ZipFile(second, "w") as archive:
        archive.writestr("dir/Second Game.gba", b"placeholder")
    dummy = path / "dummy"
    dummy.write_text("#!/bin/sh\nsleep 30\n")
    dummy.chmod(0o755)
    proc = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "omniplay.py"),
            "--no-browser",
            "--data",
            str(path / "data"),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        proc.stdout.readline()
        url = proc.stdout.readline().strip().split("Open: ", 1)[1]
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=shutil.which("chromium")
                or shutil.which("google-chrome"),
                headless=True,
                args=["--no-sandbox"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.get_by_role("button", name="Try arcade demo").click()
            page.locator("#arcade").wait_for()
            page.wait_for_timeout(250)
            page.get_by_role("button", name="Close", exact=True).click()
            assert not page.locator("dialog").is_visible()
            page.locator("nav [data-view=import]").click()
            page.locator("#path").fill(str(rom))
            page.get_by_role("button", name="Import file").click()
            page.locator("[data-decision=override]").click()
            page.locator("[data-decision=keep]").click()
            page.locator("[data-game]").wait_for()
            page.locator("[data-game]").first.click()
            page.locator("dialog strong", has_text="Stored in OMNIS").wait_for()
            rom.unlink()
            page.locator("#closeModal").click()
            page.locator("nav [data-view=import]").click()
            page.locator("#path").fill(str(second))
            page.get_by_role("button", name="Import file").click()
            for _ in range(2):
                button = page.locator(
                    "[data-decision=override],[data-decision=delete]"
                ).first
                button.wait_for()
                if button.get_attribute("data-decision") == "override":
                    button.click()
                else:
                    break
            page.locator("[data-decision=delete]").click()
            assert second.exists()
            page.locator("[data-decision=erase]").click()
            page.get_by_role("button", name=re.compile("Second Game")).wait_for()
            page.get_by_role("button", name=re.compile("Second Game")).click()
            page.locator("dialog strong", has_text="Stored in OMNIS").wait_for()
            assert not second.exists()
            page.locator("#closeModal").click()
            page.locator("header [data-view=settings]").click()
            page.locator("[data-section=engines]").click()
            page.locator("[data-override=mgba]").click()
            page.locator("#exe").fill(str(dummy))
            page.locator("[data-save-exe=mgba]").click()
            page.get_by_text("custom", exact=True).wait_for()
            page.locator("nav [data-view=library]").click()
            page.get_by_role("button", name=re.compile("Example Game")).click()
            page.locator("dialog").get_by_role(
                "button", name="Favorite", exact=False
            ).click()
            page.locator("dialog").get_by_role(
                "button", name="Unfavorite", exact=False
            ).wait_for()
            page.locator("dialog [data-play]").click()
            page.locator("#running").wait_for()
            assert "Example Game" in page.locator("#running").inner_text()
            page.locator("[data-stop]").click()
            page.locator("[data-confirm-stop]").click()
            page.locator("#running").wait_for(state="hidden")
            page.get_by_role("button", name=re.compile("Second Game")).click()
            page.locator("dialog [data-play]").click()
            page.locator("#running").wait_for()
            assert "Second Game" in page.locator("#running").inner_text()
            page.locator("[data-stop]").click()
            page.locator("[data-confirm-stop]").click()
            page.locator("#running").wait_for(state="hidden")
            page.locator("nav [data-view=home]").click()
            page.wait_for_timeout(200)
            page.screenshot(
                path=os.environ.get("OMNIPLAY_SCREENSHOT", str(path / "preview.png"))
            )
            assert not errors, errors
            browser.close()
        print(
            "Browser smoke: arcade demo, 2 imports, custom engine, favorite, 2 launches/stops, return home; PASS"
        )
    finally:
        proc.terminate()
        proc.wait(timeout=5)
