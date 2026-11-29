import json
import tempfile
import unittest
from pathlib import Path

from backup import snapshot
from run import container_observations


class InventoryTests(unittest.TestCase):
    def test_stale_container_and_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            file = root / "inventory.json"
            file.write_text(
                json.dumps(
                    [{"name": "db", "state": "running", "at": "2025-01-01T12:00:00Z"}]
                )
            )
            self.assertTrue(container_observations(file)[0]["stale"])
            src = root / "src"
            src.mkdir()
            (src / "external").symlink_to(file)
            with self.assertRaises(ValueError):
                snapshot(src, root / "out", "passphrase fixture")
