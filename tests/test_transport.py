import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class DesktopSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.proc = subprocess.Popen(
            [sys.executable, "run.py", "--demo", "--data", cls.folder.name],
            cwd=Path(__file__).resolve().parents[1],
            stdout=subprocess.PIPE,
            text=True,
        )
        cls.addClassCleanup(cls.stop)
        _, address = cls.proc.stdout.readline().strip().split(": ", 1)
        cls.origin, cls.token = address.split("/#session=")

    @classmethod
    def stop(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.proc.stdout.close()

    def request(self, token=None, origin=None, host=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Session"] = token
        if origin:
            headers["Origin"] = origin
        if host:
            headers["Host"] = host
        return urlopen(
            Request(self.origin + "/api/state", data=b"{}", headers=headers), timeout=8
        )

    def test_owner_link_and_headers(self):
        with self.request(self.token, self.origin) as res:
            self.assertIn("role", json.load(res))
            self.assertEqual(res.headers["Cache-Control"], "no-store")
            self.assertIn(
                "frame-ancestors 'none'", res.headers["Content-Security-Policy"]
            )

    def test_unauthorized_and_foreign_origins(self):
        for token, origin, host in [
            (None, None, None),
            (self.token, "https://other.example", None),
            (self.token, None, "other.example"),
        ]:
            with (
                self.subTest(origin=origin, host=host),
                self.assertRaises(HTTPError) as err,
            ):
                self.request(token, origin, host)
            self.assertEqual(err.exception.code, 403)
            err.exception.close()
