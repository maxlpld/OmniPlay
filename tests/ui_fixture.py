"""Offline rendering fixture: exercises actual UI JS with mocked HTTP responses.
This does not test the browser-to-localhost connection or real emulators.
"""

import json, os, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
state = {
    "games": [
        {
            "id": "a",
            "name": "Example Game A",
            "system": "gba",
            "favorite": True,
            "last_played": 100,
            "seconds": 180,
            "path": "/games/example-a.gba",
        },
        {
            "id": "b",
            "name": "Example Game B",
            "system": "nds",
            "favorite": False,
            "last_played": 200,
            "seconds": 0,
            "path": "/games/example-b.nds",
        },
        {
            "id": "c",
            "name": "Example Game C",
            "system": "ps2",
            "favorite": False,
            "last_played": 0,
            "seconds": 0,
            "path": "/games/example-c.iso",
        },
    ],
    "systems": {
        "gba": "Game Boy Advance",
        "nds": "Nintendo DS",
        "ps2": "PlayStation 2",
    },
    "active": None,
    "version": "0.1.0",
    "install": None,
}
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=shutil.which("chromium") or shutil.which("google-chrome"),
        headless=True,
        args=["--no-sandbox"],
    )
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    html = (
        (ROOT / "web/index.html")
        .read_text()
        .replace('<link rel="stylesheet" href="/style.css">', "")
        .replace('<script src="/app.js" defer></script>', "")
    )
    page.set_content(html)
    page.add_style_tag(content=(ROOT / "web/style.css").read_text())
    page.evaluate(
        """s=>{Object.defineProperty(window,'sessionStorage',{value:{getItem:()=>'',setItem:()=>{}}});window.fetch=async()=>({ok:true,json:async()=>s})}""",
        state,
    )
    page.add_script_tag(content=(ROOT / "web/app.js").read_text())
    page.get_by_role("heading", name="Example Game B").wait_for()
    page.locator("nav [data-view=library]").click()
    page.locator("#search").fill("Example Game C")
    assert page.locator("#results .tile").count() == 1
    page.locator("#results .tile").click()
    page.get_by_role("heading", name="Example Game C").wait_for()
    page.get_by_role("button", name="Close", exact=True).click()
    page.locator("header [data-view=settings]").click()
    page.get_by_role("button", name="Play arcade demo").click()
    page.locator("#arcade").wait_for()
    page.wait_for_timeout(200)
    page.get_by_role("button", name="Close", exact=True).click()
    page.locator("nav [data-view=home]").click()
    page.get_by_role("heading", name="Example Game B").wait_for()
    if os.environ.get("OMNIPLAY_SCREENSHOT"):
        page.screenshot(path=os.environ["OMNIPLAY_SCREENSHOT"])
    assert not errors, errors
    browser.close()
    print(
        "Offline UI fixture: home, filtering, details, navigation, arcade canvas; PASS"
    )
