import io, hashlib, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
import provision, updates
from engines import DEFAULTS, ENGINES
from package import RUNTIME


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_key_mismatch(self):
        with self.assertRaises(ValueError):
            provision.checked_key("[Flatpak Repo]\nGPGKey=YWJj\nUrl=" + provision.URL)

    def test_wrong_digest(self):
        f = self.root / "a"
        f.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "Checksum"):
            updates.stage(f, self.root / "stage", "1.0.0", "0" * 64)

    def test_default_queue(self):
        installed = set()

        def run(args, *_, **kwargs):
            app = args[-1].split("//")[0]
            if app == ENGINES["mupen"][2]:
                raise ValueError("server offline")
            installed.add(app)

        with patch("provision.remote"), patch("provision.run", run), patch(
            "provision.flatpaks", lambda *_: installed
        ), patch(
            "shutil.which", lambda x: "/usr/bin/flatpak" if x == "flatpak" else None
        ):
            q = provision.Provision(self.root, {})
            q.info = {}
            q.worker("defaults")
            self.assertEqual(len(installed), len(DEFAULTS) - 1)
            self.assertFalse(q.marker.exists())
            installed.add(ENGINES["mupen"][2])
            q.worker("defaults")
            self.assertTrue(q.marker.exists())
            self.assertEqual(q.info["percent"], 100)

    def test_rollback(self):
        old = self.root / "app"
        old.mkdir()
        (old / "keep").touch()
        with self.assertRaises(OSError):
            updates.activate(old, self.root / "absent")
        self.assertTrue((old / "keep").exists())

    def test_update(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for name in RUNTIME + ["package.py"]:
                archive.writestr(
                    "OmniPlay-0.4.0/" + name, "0.4.0" if name == "VERSION" else ""
                )
        raw = data.getvalue()
        data.seek(0)
        data.url = "https://release-assets.githubusercontent.com/file"
        url = "https://github.com/maxlpld/OmniPlay/releases/download/v0.4.0/OmniPlay-0.4.0-Linux.zip"
        metadata = dict(
            tag_name="v0.4.0",
            draft=False,
            prerelease=False,
            assets=[
                dict(
                    browser_download_url=url,
                    size=len(raw),
                    digest="sha256:" + hashlib.sha256(raw).hexdigest(),
                    name=url.split("/")[-1],
                )
            ],
        )
        install = self.root / ".local/share/omniplay-app"
        install.mkdir(parents=True)
        (install / "old").touch()
        u = updates.Updates(self.root, install, "0.3.0")
        with patch("updates.get", side_effect=[dict(id=1494740336), metadata]), patch(
            "updates.urllib.request.urlopen", return_value=data
        ), patch("pathlib.Path.home", return_value=self.root), patch(
            "updates.time.sleep"
        ):
            u.worker(False)
            self.assertEqual(u.info["phase"], "available")
            u.worker(True)
            self.assertTrue(u.restart, u.info)
            self.assertEqual((install / "VERSION").read_text(), "0.4.0")
            self.assertTrue((install.parent / "omniplay-app.previous/old").exists())
