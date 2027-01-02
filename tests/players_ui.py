"""Run with Playwright, a local chromium and a temporary OMNIS data folder."""

import os, shutil, sys, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from omniplay import Console, Library
from provision import openbios
from unittest.mock import patch

with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    os.environ["HOME"] = work
    c = Console(Library(root / "data"))
    source = root / "Beacon.gba"
    shutil.copy(ROOT / "extras/Beacon.gba", source)
    with patch("downloads.scan", return_value=""), patch.object(
        c, "ask", return_value="keep"
    ):
        game, _ = c.ingest(source)
    proc = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "omniplay.py"),
            "--no-browser",
            "--data",
            str(root / "data"),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        proc.stdout.readline()
        url = proc.stdout.readline().strip().split("Open: ", 1)[1]
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(
                executable_path=shutil.which("google-chrome") or shutil.which("chromium"), headless=True
            )
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.set_default_timeout(4500)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.click("[data-view=import]")
            page.click("[data-setup]")
            page.click('[data-setup="ps2"]')
            page.get_by_text("PS2 BIOS", exact=False).first.wait_for()
            page.click("[data-setup-done]")
            (root / "test-console.bin").write_bytes(openbios())
            page.click("[data-setup]")
            page.click('[data-setup="ps1"]')
            page.click('[data-slot="ps1.bin"]')
            page.get_by_text("test-console.bin", exact=False).first.click()
            page.locator('[data-slot="ps1.bin"]').filter(has_text="Imported").wait_for(timeout=120000)
            assert (root / "data/system-files/ps1/ps1.bin").read_bytes() == (root / "test-console.bin").read_bytes()
            page.click("[data-setup-done]")
            print("PASS console checklist, picker, scanned import and original preservation")
            page.click("[data-view=home]")
            page.click("#who")
            page.click("[data-add-player]")
            page.fill("#player-name", "Alex")
            page.click('[data-avatar="forest"]')
            page.click("[data-save-player]")
            page.wait_for_selector("#setting .player-card:nth-child(3)")
            page.click("[data-view=home]")
            page.click("[data-play]")
            page.wait_for_selector(".chooser")
            page.wait_for_timeout(450)
            assert page.locator("[data-as]").count() == 2
            assert not page.locator("#running").is_visible()
            if os.environ.get("OMNIS_PREVIEW"):
                page.screenshot(path=os.environ["OMNIS_PREVIEW"] + "/players.png")
            page.keyboard.press("Escape")
            page.click("[data-view=settings]")
            page.click("[data-section=storage]")
            page.wait_for_selector(".disk-game")
            if os.environ.get("OMNIS_PREVIEW"):
                page.screenshot(path=os.environ["OMNIS_PREVIEW"] + "/storage.png")
            page.click(".disk-game")
            page.click("[data-delete-kind=keep]")
            assert Path(game["path"]).is_file()
            page.click("[data-confirm-remove]")
            page.get_by_text("No games installed yet.").wait_for()
            assert source.is_file() and not Path(game["path"]).exists()
            page.click("[data-section=steam]")
            page.wait_for_selector("[data-sync-steam]")
            assert not errors, errors
            print(
                "PASS profile creation, pre-launch choice, storage, safe removal and Steam settings"
            )
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=8)
