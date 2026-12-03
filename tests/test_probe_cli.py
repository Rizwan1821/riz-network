import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ProbeReportTests(unittest.TestCase):
    def test_local_listener_and_closed_endpoint_share_the_normal_store(self):
        with tempfile.TemporaryDirectory() as temp, socket.socket() as listener, socket.socket() as reserved:
            folder = Path(temp)
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            reserved.bind(("127.0.0.1", 0))
            inventory = folder / "services.json"
            inventory.write_text(json.dumps([
                {"name": "Receiver", "port": listener.getsockname()[1]},
                {"name": "No listener", "port": reserved.getsockname()[1]},
            ]))
            command = [
                sys.executable, "run.py", "probe", "--inventory", str(inventory),
                "--data", str(folder / "data"), "--json",
            ]
            for count in (1, 2):
                result = subprocess.run(command, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 1, result.stderr)
                opened, closed = json.loads(result.stdout)
                self.assertEqual([opened["last"]["up"], closed["last"]["up"]], [1, 0])
                self.assertEqual([len(opened["samples"]), len(closed["samples"])], [count, count])
            (folder / "data" / "mode.txt").write_text("riz-network/demo")
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn("separate data folder", result.stderr)
