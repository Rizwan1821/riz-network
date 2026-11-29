import socket
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backup import recover, relative, snapshot
from run import Network


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.src = self.root / "src"
        self.src.mkdir()
        (self.src / "a").write_text("private fixture")

    def test_restore_authentication_and_no_overwrite(self):
        repo = self.root / "backups"
        pw = "synthetic passphrase"
        name = snapshot(self.src, repo, pw)["name"]
        file = repo / name
        self.assertNotIn(b"private fixture", file.read_bytes())
        with self.assertRaises(ValueError):
            recover(file, "incorrect password")
        dest = self.root / "restored"
        recover(file, pw, dest)
        self.assertEqual((dest / "a").read_text(), "private fixture")
        with self.assertRaises(FileExistsError):
            recover(file, pw, dest)
        b = bytearray(file.read_bytes())
        b[-1] ^= 1
        file.write_bytes(b)
        with self.assertRaises(ValueError):
            recover(file, pw)

    def test_paths_and_probe(self):
        for name in ("../a", "/a", "c:test", "CON/file"):
            with self.assertRaises(ValueError):
                relative(name)
        with self.assertRaises(ValueError):
            snapshot(self.src, self.src / "nested", "test password here")
        app = Network(
            self.root,
            SimpleNamespace(source=self.src, key_file=None, inventory=None, demo=False),
        )
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            app.services = {"test": server.getsockname()[1]}
            app.action("operator", "probe", {})
        self.assertEqual(
            app.action("operator", "state", {})["services"][0]["uptime"], 100
        )
        with self.assertRaises(ValueError):
            app.action("operator", "release", {"name": "unknown", "note": "none"})
