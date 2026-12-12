"""Integration checks start only temporary, disposable loopback sites."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import host
from health import Check, measure


class StaticSite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "index.html"
        self.index.write_bytes(b"<h1>First</h1>")
        self.manifest = self.root / "site.json"
        self.manifest.write_text('["index.html"]')
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.site = host.Site(self.root, self.port)
        self.addCleanup(self.site.stop)

    def fetch(self, path="/", method="GET", headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read(), response.headers
        finally:
            connection.close()

    def test_stage_limits_and_manifest_boundaries(self):
        for invalid in ["../file.js", "/index.html", "nested/../file.js", "a\\b.css",
                        ".private", "CON.html", "file.exe", "INDEX.html", 12]:
            self.manifest.write_text(json.dumps(["index.html", invalid]))
            self.assertRaises(ValueError, host.stage, self.root)
        self.manifest.write_text("[]")
        self.assertRaises(ValueError, host.stage, self.root)
        self.manifest.write_text('["index.html"]')
        self.index.write_bytes(b" ")
        self.assertRaises(ValueError, host.stage, self.root)
        self.index.write_bytes(b"x" * 128)
        with patch.object(host, "MAX_BYTES", 64):
            self.assertRaises(ValueError, host.stage, self.root)
        self.assertRaises(ValueError, host.stage, self.index)
        self.assertRaises(ValueError, host.Site, self.root, 80)
        self.assertRaises(ValueError, self.site.command, "rollback")
        self.assertRaises(ValueError, self.site.command, "shell")

    def test_no_linked_assets(self):
        link = self.root / "linked.html"
        self.manifest.write_text('["index.html","linked.html"]')
        link.hardlink_to(self.index)
        self.assertRaises(ValueError, host.stage, self.root)
        link.unlink()
        link.symlink_to(self.index)
        self.assertRaises(ValueError, host.stage, self.root)
        self.manifest.unlink()
        self.manifest.symlink_to(self.index)
        self.assertRaises(ValueError, host.stage, self.root)

    def test_preview_and_stdin_shutdown(self):
        cmd = [sys.executable, "host.py", "--root", str(self.root), "--port", str(self.port)]
        report = subprocess.check_output(cmd, timeout=5)
        self.assertFalse(json.loads(report)["running"])
        self.assertFalse(measure(self.port, Check())[0])
        run = subprocess.run(cmd + ["--control"], input="start\nstatus\n", text=True,
                             capture_output=True, timeout=10, check=True)
        self.assertTrue(json.loads(run.stdout.splitlines()[-1])["running"])
        self.assertFalse(measure(self.port, Check())[0])

    def test_no_root_or_port_takeover(self):
        with patch.object(os, "geteuid", create=True, return_value=0):
            self.assertRaises(ValueError, self.site.start)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", self.port))
            listener.listen()
            self.assertRaises(OSError, self.site.start)
            self.assertFalse(self.site.command("status")["running"])

    def test_private_routes_and_redacted_statistics(self):
        (self.root / "notes.html").write_text("unlisted")
        self.site.command("start")
        self.assertRaises(ValueError, self.site.start)
        self.assertTrue(measure(self.port, Check("http"))[0])
        status, body, headers = self.fetch("/?sensitive=not-logged")
        self.assertEqual((status, body), (200, self.index.read_bytes()))
        self.assertIn("sandbox allow-scripts", headers["Content-Security-Policy"])
        self.assertEqual(self.fetch("/index.html", "HEAD")[1], b"")
        for path in ["/notes.html", "/site.json", "/../index.html", "/%2e%2e/index.html", "/api/status"]:
            self.assertEqual(self.fetch(path)[0], 404)
        self.assertEqual(self.fetch("/", headers={"Host":"example.test"})[0], 403)
        self.assertEqual(self.fetch("/", "POST")[0], 501)
        report = self.site.command("status")
        self.assertEqual(report["responses"]["404"], 5)
        self.assertNotIn("sensitive", json.dumps(report))

    def test_failed_deployment_preserves_active_and_previous_builds(self):
        self.site.start()
        old = self.site.command("status")["sha256"]
        self.index.write_bytes(b"Second")
        (self.root / "styles").mkdir()
        (self.root / "styles" / "app.css").write_bytes(b"body {}")
        self.manifest.write_text('["index.html","styles/app.css"]')
        new = self.site.command("preview")["sha256"]
        self.assertNotEqual(old, new)
        self.assertEqual(self.fetch()[1], b"<h1>First</h1>")
        self.assertEqual(self.site.command("deploy")["sha256"], new)
        self.assertEqual(self.fetch("/styles/app.css")[1], b"body {}")
        self.index.unlink()
        self.assertRaises(ValueError, self.site.command, "deploy")
        self.assertEqual(self.fetch()[1], b"Second")
        self.assertEqual(self.site.command("rollback")["sha256"], old)
        self.assertEqual(self.fetch("/styles/app.css")[0], 404)
        self.assertEqual(self.fetch()[1], b"<h1>First</h1>")
        self.site.command("restart")
        self.assertEqual(self.fetch()[1], b"<h1>First</h1>")
        with socket.create_connection(("127.0.0.1", self.port), timeout=1) as slow:
            slow.sendall(b"GET / HTTP/1.1\r\n")
            time.sleep(0.05)
            start = time.monotonic()
            self.assertFalse(self.site.command("stop")["running"])
            self.assertLess(time.monotonic() - start, 1.5)
        self.assertFalse(measure(self.port, Check())[0])
