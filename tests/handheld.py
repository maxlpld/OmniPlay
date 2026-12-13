import tempfile, subprocess, sys, os, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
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
        env={**os.environ, "HOME": tmp},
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
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(
                """window.padsTest=[0,1].map(index=>({index,id:'Pad '+index,axes:[0,0],buttons:Array.from({length:17},()=>({pressed:false}))}));navigator.getGamepads=()=>padsTest;"""
            )
            page.goto(url)
            page.get_by_text("2 connected").wait_for()

            def tap(i):
                for v in [True, False]:
                    page.evaluate("([i,v])=>padsTest[1].buttons[i].pressed=v", [i, v])
                    page.wait_for_timeout(100)

            tap(4)
            page.locator("[data-tv]").click()
            assert page.evaluate('document.body.classList.contains("tv")')
            page.locator("[data-demo]").click()
            tap(9)
            assert page.evaluate("demo.paused")
            tap(1)
            assert not page.locator("dialog").is_visible()
            page.locator("[data-view=import]").click()
            (path / "disc.iso").write_bytes(b"disc")
            page.locator("#path").fill(tmp)
            page.locator("[data-import=folder]").click()
            page.locator("[data-choice=ps2]").click()
            button = page.locator("[data-decision=override],[data-decision=keep]").first
            button.wait_for()
            if button.get_attribute("data-decision") == "override":
                button.click()
            page.locator("[data-decision=keep]").click()
            page.locator("[data-game]").first.wait_for()
            page.locator("[data-view=import]").click()
            page.locator("[data-beacon]").click()
            button = page.locator("[data-decision=override],dialog [data-play]").first
            button.wait_for()
            if button.get_attribute("data-decision") == "override":
                button.click()
            page.locator("dialog [data-play]").wait_for()
            tap(1)
            page.locator("[data-view=home]").click()
            for w, h in [(1280, 720), (1920, 1080), (1280, 800)]:
                page.set_viewport_size(dict(width=w, height=h))
                page.wait_for_timeout(100)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if os.environ.get("PREVIEW"):
                page.screenshot(path=os.environ["PREVIEW"])
            assert not errors, errors
            browser.close()
            print("PASS: second gamepad, demo pause, TV layout, review, Beacon")
    finally:
        proc.terminate()
        proc.wait(timeout=5)
