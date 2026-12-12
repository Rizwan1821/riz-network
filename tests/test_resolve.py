import argparse
import io
import json
import socket
import subprocess
import sys
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from resolve import address, hostname, main, resolve


class Resolution(unittest.TestCase):
    def test_local_resolver_round_trip(self):
        expected = {item[4][0] for item in socket.getaddrinfo("localhost", None, type=socket.SOCK_STREAM)}
        self.assertTrue(expected)
        args = [sys.executable, "resolve.py", "localhost"]
        for value in sorted(expected):
            args.extend(["--expect", value])
        output = subprocess.check_output(args, timeout=8)
        self.assertEqual(json.loads(output)["observed"], sorted(expected))

    def test_exact_sets_and_no_connections(self):
        entries = [(socket.AF_INET, 1, 6, "", ("127.0.0.1", 0))] * 2
        entries.append((socket.AF_INET6, 1, 6, "", ("::1", 0, 0, 0)))
        with patch("socket.getaddrinfo", return_value=entries) as lookup, patch("socket.socket") as connect:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["App.Test.", "--expect", "127.0.0.1", "--expect", "0:0:0:0:0:0:0:1"]), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "match")
            lookup.assert_called_once_with("app.test.", None, socket.AF_UNSPEC, socket.SOCK_STREAM)
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["app.test", "--expect", "192.0.2.1"]), 1)
            report = json.loads(output.getvalue())
            self.assertEqual(report["unexpected"], ["127.0.0.1", "::1"])
            self.assertEqual(report["missing"], ["192.0.2.1"])
            connect.assert_not_called()

    def test_deadline_and_resolver_error(self):
        done = threading.Event()
        def stall(*args):
            done.wait(2)
            return []
        with patch("socket.getaddrinfo", side_effect=stall):
            try:
                self.assertEqual(resolve("app.test", {"127.0.0.1"}, 0.01)["status"], "timeout")
            finally:
                done.set()
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("internal detail")):
            report = resolve("app.test", {"127.0.0.1"})
            self.assertEqual(report["status"], "unresolved")
            self.assertNotIn("internal detail", json.dumps(report))

    def test_reject_invalid_input(self):
        for value in ("127.0.0.1", "::1", "-host", "abc..test", "abc:8080", "x\n",
                      "*.test", "https://app.test/", "x" * 64 + ".test"):
            self.assertRaises(argparse.ArgumentTypeError, hostname, value)
        for value in ("localhost", "127.0.0.1/8", "fe80::1%eth0"):
            self.assertRaises(argparse.ArgumentTypeError, address, value)
