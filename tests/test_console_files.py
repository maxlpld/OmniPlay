"""Use synthetic files only. No console secrets or commercial firmware."""
from pathlib import Path
import tempfile, unittest, zipfile
from unittest.mock import patch
import downloads, provision
from omniplay import verified_copy


class ConsoleFiles(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        scanner = patch("downloads.scan", return_value="")
        self.scan = scanner.start()
        self.addCleanup(scanner.stop)

    def store(self, system, slot, contents):
        source = self.root / slot
        source.write_bytes(contents)
        provision.import_system(self.root, system, slot, source, {}, verified_copy)
        self.assertEqual(source.read_bytes(), contents)
        return provision.vault(self.root, system, slot)

    def test_bad_import_keeps_previous(self):
        path = self.store("ps2", "ps2.bin", b"a" * (4 << 20))
        self.assertTrue(provision.checklist(self.root)["ps2"]["files"][0]["present"])
        with self.assertRaises(ValueError):
            self.store("ps2", "ps2.bin", b"tiny")
        self.scan.return_value = downloads.Detection("flagged")
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.store("ps2", "ps2.bin", b"b" * (4 << 20))
        self.assertEqual(path.read_bytes(), b"a" * (4 << 20))
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_links_and_unknown_slot(self):
        fake = self.root / "fake.bin"
        fake.symlink_to(self.root / "real.bin")
        fake.write_bytes(bytes(512))
        with self.assertRaises(ValueError):
            provision.import_system(self.root, "xbox", "mcpx.bin", fake, {}, verified_copy)
        with self.assertRaises(ValueError):
            provision.vault(self.root, "ps2", "../outside")

    def test_ps2_wizard_and_two_profiles(self):
        self.store("ps2", "ps2.bin", bytes(4 << 20))
        for base in (self.root / "alex", self.root / "max"):
            profile = base / "engines/profiles/pcsx2/config/PCSX2"
            ini = profile / "inis/PCSX2.ini"
            def configure(source, args):
                self.assertEqual(args, ["-testconfig"])
                ini.parent.mkdir(parents=True)
                ini.write_text("[UI]\nSetupWizardIncomplete = true\n[Audio]\nVolume = 43\n")
            provision.prepare_bios("pcsx2", "native", base, self.root, {})
            provision.setup_console("ps2", "native", base, self.root, {}, configure)
            self.assertTrue((profile / "bios/omnis.bin").is_file())
            self.assertIn("Volume = 43", ini.read_text())
            self.assertIn("SetupWizardIncomplete = false", ini.read_text())
            self.assertIn("BIOS = omnis.bin", ini.read_text())

    def test_rpc_install_once(self):
        self.store("ps3", "PS3UPDAT.PUP", b"SCEUF\0\0\0" + bytes(1 << 20))
        calls = []
        def install(source, args):
            calls.append(args)
            sentinel = self.root / "engines/profiles/rpcs3/config/rpcs3/dev_flash/vsh/module/vsh.self"
            sentinel.parent.mkdir(parents=True)
            sentinel.touch()
        for _ in range(2):
            provision.setup_console("ps3", "native", self.root, self.root, {}, install)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ["--headless", "--installfw"])

    def test_disk_save_is_preserved(self):
        self.store("xbox", "mcpx.bin", bytes(512))
        self.store("xbox", "flash.bin", bytes(262144))
        image = b"QFI\xfb" + (3).to_bytes(4, "big")
        with self.assertRaises(ValueError):
            self.store("xbox", "disk.qcow2", image + b"x" + bytes(512))
        self.store("xbox", "disk.qcow2", image + bytes(512))
        folder = self.root / "engines/profiles/xbox/data/xemu/xemu"
        for _ in range(2):
            provision.setup_console("xbox", "native", self.root, self.root, {}, None)
            disk = folder / "disk.qcow2"
            with disk.open("ab") as out:
                out.write(b"save")
        self.assertTrue(disk.read_bytes().endswith(b"savesave"))
        self.assertIn("bootrom_path", (folder / "xemu.toml").read_text())

    def test_zip_worker_and_unsafe_names(self):
        def worker(path, action, out, limit):
            self.assertEqual(action, "firmware")
            downloads.firmware_stream(path, out)
            return 0, ""
        self.store("switch", "prod.keys", b"dummy")
        path = self.root / "example.zip"
        name = "a" * 32 + ".nca"
        with patch("downloads.worker", side_effect=worker):
            for prefix in ("../", "folder/"):
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr(prefix + name, b"example")
                if prefix == "../":
                    with self.assertRaises(ValueError):
                        self.store("switch", "firmware.zip", path.read_bytes())
                else:
                    self.store("switch", "firmware.zip", path.read_bytes())
            provision.setup_console("switch", "native", self.root, self.root, {}, None)
            directory = self.root / "engines/profiles/switch/data/eden/nand/system/Contents/registered"
            self.assertEqual((directory / name).read_bytes(), b"example")
