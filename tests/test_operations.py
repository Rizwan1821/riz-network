"""Exercise the real desktop transport and scheduled backup with private temporary data."""
import io
import json
import secrets
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import localapp
import scheduled
from backup import recover
from run import Network, configure


class Operations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_real_operator_http_and_recovery(self):
        launch = io.StringIO()
        ready = threading.Event()
        servers = []

        class Desktop(ThreadingHTTPServer):
            def serve_forever(self):
                servers.append(self)
                ready.set()
                super().serve_forever(0.03)

        def request(op, data=None, status=200, token=None, content="application/json"):
            client = HTTPConnection("127.0.0.1", servers[0].server_port, timeout=10)
            try:
                headers = {"X-Session": token or session, "Content-Type": content}
                client.request("GET" if data is None else "POST", op,
                               None if data is None else json.dumps(data), headers)
                reply = client.getresponse()
                self.assertEqual(reply.status, status)
                return json.load(reply) if data is not None else reply.read()
            finally:
                client.close()

        inventory = self.root / "services.json"
        inventory.write_text('[{"name":"Local","port":9999}]')
        argv = ["run.py", "--demo", "--data", str(self.root), "--inventory", str(inventory)]
        with patch.object(sys, "argv", argv), patch.object(localapp, "ThreadingHTTPServer", Desktop), redirect_stdout(launch):
            thread = threading.Thread(target=localapp.serve, args=(Network, "riz-network", configure))
            thread.start()
            self.assertTrue(ready.wait(5))
            try:
                session = launch.getvalue().strip().split("#session=")[1]
                self.assertIn(b"RIZ Network", request("/"))
                self.assertIn(b"service.alerts", request("/app.js"))
                request("/operations.sqlite", status=404)
                request("/api/state", {}, 403, "wrong")
                request("/api/state", {}, 415, content="text/plain")
                request("/api/state", [], 400)
                request("/api/unknown", {}, 400)
                request("/api/toggle", {"name": "Local"})
                request("/api/release", {"name": "Local", "note": "test"})
                state = request("/api/state", {})
                self.assertTrue(state["services"][0]["paused"])
                self.assertEqual(state["mode"], "demo")
                snapshot = request("/api/backup", {})["name"]
                request("/api/verify", {"name": "../file"}, 400)
                request("/api/verify", {"name": snapshot})
                request("/api/restore", {"name": snapshot})
                request("/api/restore", {"name": snapshot}, 400)
                restored = self.root / "restored" / Path(snapshot).stem / "service.conf"
                self.assertEqual(restored.read_text(), "mode=training\n")
                self.assertNotIn(session, json.dumps(request("/api/state", {})))
            finally:
                servers[0].shutdown()
                thread.join(5)
                self.assertFalse(thread.is_alive())

    def test_scheduled_snapshot_and_verify(self):
        source = self.root / "source"
        source.mkdir()
        repo = self.root / "repo"
        key = self.root / "private"
        key.write_text(secrets.token_urlsafe(24))
        (source / "config").write_text("test")
        cmd = ["scheduled.py", "--source", str(source), "--repo", str(repo), "--key-file", str(key)]
        with patch.object(sys, "argv", cmd), redirect_stdout(io.StringIO()) as result:
            scheduled.main()
        self.assertIn("Verified", result.getvalue())
        self.assertNotIn(key.read_text(), result.getvalue())
        self.assertEqual(recover(next(repo.glob("*.rzb")), key.read_text())["files"], 1)

    def test_operator_configuration_boundaries(self):
        args = SimpleNamespace(demo=False, key_file=None, source=None, interval=14, inventory=None)
        self.assertRaises(ValueError, Network, self.root, args)
        args.interval = 0
        app = Network(self.root, args)
        self.assertRaises(ValueError, app.action, "operator", "backup", {})
        args.source = self.root
        args.key_file = self.root / "inside"
        args.key_file.write_text(secrets.token_urlsafe(24))
        self.assertRaises(ValueError, Network, self.root, args)
        args.source, args.demo = None, True
        self.assertRaises(ValueError, Network, self.root, args)

    def test_linked_secret_rejected_before_and_after_launch(self):
        source = self.root / "source"
        source.mkdir()
        secret = self.root / "key"
        secret.write_text(secrets.token_urlsafe(32))
        args = SimpleNamespace(demo=False, key_file=secret, source=source, inventory=None)
        app = Network(self.root, args)
        alias = source / "alias"
        alias.hardlink_to(secret)
        self.assertRaises(ValueError, Network, self.root, args)
        self.assertRaises(ValueError, app.action, "operator", "backup", {})
        self.assertFalse(app.repo.exists())
        alias.unlink()
        alias = self.root / "link"
        alias.symlink_to(secret)
        args.key_file = alias
        self.assertRaises(ValueError, Network, self.root, args)
        args.key_file = secret
        for bad in ("short", "x" * 65537):
            secret.write_text(bad)
            self.assertRaises(ValueError, Network, self.root, args)

    def test_scheduler_rejects_source_secret_without_echo(self):
        from contextlib import redirect_stderr
        secret = self.root / "private"
        secret.write_text(secrets.token_urlsafe(24))
        cmd = ["scheduled.py", "--source", str(self.root), "--repo", str(self.root / "repo"),
               "--key-file", str(secret)]
        with patch.object(sys, "argv", cmd), redirect_stderr(io.StringIO()) as errors:
            self.assertRaises(SystemExit, scheduled.main)
        self.assertIn("outside the source", errors.getvalue())
        self.assertNotIn(secret.read_text(), errors.getvalue())
